"""Historical migration (M30) — dry-run staging then controlled commit.

Idempotent per source content: the same row set stages to the same batch.
Every row is validated against the live registry before commit; invalid rows
are flagged NEEDS_REVIEW and never inserted. Duplicates of an external booking
reference are refused (one source exam -> one migrated exam).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import MigrationBatch, MigrationRow
from app.models.ops import ExamSourceLink
from app.models.registry import Centre, ExamType, Language


def _source_hash(rows: list[dict]) -> str:
    canonical = json.dumps(rows, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _validate_row(db: Session, row: dict, seen_refs: set[str]) -> tuple[str, str]:
    """Return (mapping_state, issue) without touching operational tables."""
    problems: list[str] = []

    tfn = str(row.get("tfn", "")).strip()
    if not tfn or not tfn.isdigit():
        problems.append("missing or non-numeric TFN")

    try:
        datetime.fromisoformat(f"{row['date']}T{row.get('time', '09:00')}:00")
    except (KeyError, ValueError, TypeError):
        problems.append("missing or unparseable exam date")

    for field, model in (("centre_id", Centre), ("language_id", Language),
                         ("exam_type_id", ExamType)):
        raw = str(row.get(field, "")).strip()
        try:
            oid = uuid.UUID(raw)
        except ValueError:
            problems.append(f"invalid {field}")
            continue
        if db.get(model, oid) is None:
            problems.append(f"unknown {field}")

    ref = str(row.get("ref", "")).strip()
    if ref:
        if ref in seen_refs:
            problems.append("duplicate external booking reference within batch")
        elif db.execute(
            select(ExamSourceLink.id).where(ExamSourceLink.external_booking_ref == ref)
        ).scalar_one_or_none() is not None:
            problems.append("external booking reference already migrated")
        seen_refs.add(ref)

    return ("NEEDS_REVIEW" if problems else "MAPPED", "; ".join(problems))


def dry_run(db: Session, rows: list[dict], actor_request=None) -> dict:
    source_hash = _source_hash(rows)
    existing = db.execute(
        select(MigrationBatch).where(
            MigrationBatch.source_hash == source_hash,
            MigrationBatch.mode == "DRY_RUN",
        )
    ).scalar_one_or_none()
    if existing:
        return {"batch_id": str(existing.id), "rows": existing.row_count,
                "issues": existing.error_count, "status": existing.status,
                "mode": existing.mode, "idempotent": True}

    batch = MigrationBatch(
        source_hash=source_hash,
        mode="DRY_RUN",
        status="STAGED",
        row_count=len(rows),
    )
    db.add(batch)
    db.flush()
    issues = 0
    seen_refs: set[str] = set()
    for i, row in enumerate(rows, start=1):
        mapping_state, problem = _validate_row(db, row, seen_refs)
        if mapping_state != "MAPPED":
            issues += 1
        db.add(MigrationRow(
            batch_id=batch.id,
            row_no=i,
            payload=row,
            mapping_state=mapping_state,
            issue=problem,
        ))
    batch.error_count = issues
    audit(db, actor_request, "migration.dry_run", "migration_batch", batch.id,
          {"rows": len(rows), "issues": issues})
    return {"batch_id": str(batch.id), "rows": len(rows), "issues": issues,
            "status": batch.status, "mode": batch.mode, "idempotent": False}


def commit(db: Session, batch_id: uuid.UUID, actor_request=None) -> dict:
    batch = db.get(MigrationBatch, batch_id)
    if batch is None:
        raise ValueError("batch not found")
    if batch.mode == "COMMIT" and batch.status == "COMMITTED":
        raise ValueError("batch already committed")
    if batch.mode == "DRY_RUN" and batch.error_count and batch.row_count == batch.error_count:
        raise ValueError("all rows need review; commit refused")
    rows = db.execute(
        select(MigrationRow).where(MigrationRow.batch_id == batch.id)
    ).scalars().all()
    mapped = 0
    from app.models.ops import Examination, ExamSourceLink
    from app.models.registry import Student
    from app.services.timeutil import dubai_tz, to_utc
    for row in rows:
        if row.mapping_state != "MAPPED":
            continue
        payload = row.payload
        student = db.execute(
            select(Student).where(Student.authority == "RTA", Student.tfn == payload["tfn"])
        ).scalar_one_or_none()
        if student is None:
            student = Student(tfn=payload["tfn"], name=payload.get("name", ""),
                              history_completeness="PARTIAL")
            db.add(student)
            db.flush()
        start = to_utc(datetime.fromisoformat(f"{payload['date']}T{payload.get('time', '09:00')}:00")
                       .replace(tzinfo=dubai_tz()))
        exam = Examination(
            exam_ref=f"EX-MIG-{batch.id.hex[:6].upper()}-{row.row_no:04d}",
            student_id=student.id,
            centre_id=uuid.UUID(payload["centre_id"]),
            language_id=uuid.UUID(payload["language_id"]),
            exam_type_id=uuid.UUID(payload["exam_type_id"]),
            start_utc=start,
            end_utc=start.replace(minute=start.minute + 30),
            operational_state="COMPLETED" if payload.get("outcome") else "SCHEDULED",
            official_outcome=payload.get("outcome", "UNKNOWN"),
        )
        db.add(exam)
        db.flush()
        db.add(ExamSourceLink(exam_id=exam.id, external_booking_ref=payload.get("ref", ""),
                              source_revision=1))
        row.target_ref = str(exam.id)
        row.mapping_state = "COMMITTED"
        mapped += 1
    batch.mode = "COMMIT"
    batch.status = "COMMITTED"
    batch.approved_by = "migration.commit"
    audit(db, actor_request, "migration.committed", "migration_batch", batch.id,
          {"mapped": mapped})
    return {"batch_id": str(batch.id), "committed": mapped,
            "skipped": batch.row_count - mapped, "status": batch.status}

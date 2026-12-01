"""Historical migration (M30) — dry-run staging then controlled commit."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import MigrationBatch, MigrationRow


def dry_run(db: Session, rows: list[dict], actor_request=None) -> dict:
    batch = MigrationBatch(
        source_hash=f"dry:{uuid.uuid4().hex}",
        mode="DRY_RUN",
        status="STAGED",
        row_count=len(rows),
    )
    db.add(batch)
    db.flush()
    issues = 0
    for i, row in enumerate(rows, start=1):
        mapping_state = "MAPPED"
        problem = ""
        tfn = str(row.get("tfn", "")).strip()
        if not tfn or not tfn.isdigit():
            mapping_state = "NEEDS_REVIEW"
            problem = "missing or non-numeric TFN"
            issues += 1
        if not row.get("date"):
            mapping_state = "NEEDS_REVIEW"
            problem = (problem + "; " if problem else "") + "missing exam date"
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
            "status": batch.status, "mode": batch.mode}


def commit(db: Session, batch_id: uuid.UUID, actor_request=None) -> dict:
    batch = db.get(MigrationBatch, batch_id)
    if batch is None:
        raise ValueError("batch not found")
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

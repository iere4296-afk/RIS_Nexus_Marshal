"""Official RTA result import (M15) — staged import, matching, revision history (§7.4)."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import OutboxEvent
from app.models.ops import Examination, ExamSourceLink
from app.models.quality import (
    ResultRevision,
    RtaImportBatch,
    RtaResultRow,
)
from app.models.registry import Student

NORMALIZED = {"PASS": "PASSED", "FAIL": "FAILED", "ABSENT": "NONE", "NO_SHOW": "NONE"}


def normalize_status(raw: str) -> str:
    return NORMALIZED.get((raw or "").strip().upper(), (raw or "UNKNOWN").strip().upper())


def stage_import(
    db: Session,
    rows: list[dict],
    filename: str = "upload.csv",
    mode: str = "DRY_RUN",
    actor_request=None,
) -> RtaImportBatch:
    payload = json.dumps(rows, sort_keys=True, default=str)
    batch = RtaImportBatch(
        source_hash=hashlib.sha256(payload.encode()).hexdigest(),
        filename=filename,
        mode=mode,
        state="STAGED",
        row_count=len(rows),
    )
    existing = db.execute(
        select(RtaImportBatch).where(
            RtaImportBatch.source_hash == batch.source_hash,
            RtaImportBatch.mode == mode,
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    db.add(batch)
    db.flush()

    for i, row in enumerate(rows, start=1):
        rr = RtaResultRow(batch_id=batch.id, row_no=i, payload=row,
                          raw_status=str(row.get("status", "")))
        match_exam, detail = match_row(db, row)
        rr.normalized_status = normalize_status(row.get("status", ""))
        if match_exam is not None:
            rr.matched_exam_id = match_exam.id
            rr.match_status = "MATCHED"
            rr.match_detail = detail
        else:
            rr.match_status = "NEEDS_REVIEW" if detail else "UNMATCHED"
            rr.match_detail = detail or "no authoritative exam reference and no unambiguous secondary match"
        db.add(rr)
        if match_exam is not None and rr.match_status == "MATCHED":
            _upsert_revision(db, match_exam, rr, actor_request)
    errors = db.execute(
        select(RtaResultRow).where(
            RtaResultRow.batch_id == batch.id, RtaResultRow.match_status == "NEEDS_REVIEW"
        )
    ).scalars().all()
    batch.error_count = len(errors)
    audit(db, actor_request, "results.import_staged", "rta_import_batch", batch.id,
          {"rows": len(rows), "mode": mode})
    return batch


def commit_batch(db: Session, batch_id: uuid.UUID, approver: str = "",
                 actor_request=None) -> RtaImportBatch:
    batch = db.get(RtaImportBatch, batch_id)
    if batch is None:
        raise ValueError("batch not found")
    if batch.mode == "DRY_RUN":
        batch.mode = "COMMIT"
    batch.state = "COMMITTED"
    batch.approved_by = approver
    audit(db, actor_request, "results.batch_committed", "rta_import_batch", batch.id, {})
    return batch


def match_row(db: Session, row: dict) -> tuple[Examination | None, str]:
    """Exact exam ID or RTA booking reference first; then TFN+date+centre/type secondary."""
    exam_id = row.get("exam_id")
    if exam_id:
        exam = db.get(Examination, uuid.UUID(str(exam_id)))
        if exam:
            return exam, "exact exam id"
    ref = row.get("booking_ref")
    if ref:
        link = db.execute(
            select(ExamSourceLink).where(ExamSourceLink.external_booking_ref == str(ref))
        ).scalars().first()
        if link:
            return db.get(Examination, link.exam_id), "booking reference"
    tfn = str(row.get("tfn", "")).strip()
    date_s = str(row.get("exam_date", ""))
    if tfn and date_s:
        student = db.execute(
            select(Student).where(Student.authority == "RTA", Student.tfn == tfn)
        ).scalar_one_or_none()
        if student is None:
            return None, "unknown TFN"
        day = datetime.strptime(date_s, "%Y-%m-%d")
        exams = db.execute(
            select(Examination)
            .where(
                Examination.student_id == student.id,
                Examination.start_utc >= day.replace(tzinfo=UTC),
                Examination.start_utc < day.replace(tzinfo=UTC) + timedelta(days=1),
                Examination.operational_state.notin_(["CANCELLED"]),
            )
            .order_by(Examination.start_utc)
        ).scalars().all()
        centre = row.get("centre")
        if centre:
            from app.services.booking_intake import _resolve_centre
            c = _resolve_centre(db, centre)
            exams = [e for e in exams if c and str(e.centre_id) == str(c.id)]
        if len(exams) == 1:
            return exams[0], "TFN+date secondary match (unique)"
        if len(exams) > 1:
            return None, f"ambiguous: {len(exams)} same-day exams"
    return None, ""


def _upsert_revision(db: Session, exam: Examination, row: RtaResultRow, actor_request) -> ResultRevision:
    prior = db.execute(
        select(ResultRevision)
        .where(ResultRevision.exam_id == exam.id)
        .order_by(ResultRevision.effective_at.desc())
    ).scalars().first()
    status = row.normalized_status
    if prior is not None and prior.normalized_status == status and prior.source_row_id == row.id:
        return prior
    rev = ResultRevision(
        exam_id=exam.id,
        normalized_status=status,
        source_row_id=row.id,
        effective_at=datetime.now(UTC),
        supersedes_id=prior.id if prior else None,
    )
    db.add(rev)
    db.flush()
    exam.official_outcome = status
    audit(db, actor_request, "result.revision", "result_revision", rev.id,
          {"exam_ref": exam.exam_ref, "status": status,
           "supersedes": str(prior.id) if prior else None})
    db.add(OutboxEvent(
        event_type="result.revision_recorded",
        entity_type="result_revision",
        entity_id=str(rev.id),
        dedupe_key=f"result.revision_recorded:{rev.id}",
        payload={"exam_id": str(exam.id), "student_id": str(exam.student_id),
                 "status": status, "result_revision_id": str(rev.id)},
    ))
    return rev

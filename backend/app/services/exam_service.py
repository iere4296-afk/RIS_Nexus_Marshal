"""Examination lifecycle commands (M04) — state machine transitions only via commands."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.ops import Examination, ExamScheduleRevision
from app.services.reservations import release_exam_reservations

VALID_TRANSITIONS: dict[str, set[str]] = {
    "SCHEDULED": {"AWAITING_CONFIRMATION", "CONFIRMED", "READY", "CANCELLED", "RESCHEDULED"},
    "AWAITING_CONFIRMATION": {"CONFIRMED", "READY", "CANCELLED", "RESCHEDULED", "SCHEDULED"},
    "CONFIRMED": {"READY", "LIVE", "CANCELLED", "RESCHEDULED"},
    "READY": {"LIVE", "CANCELLED", "RESCHEDULED", "CONFIRMED"},
    "LIVE": {"COMPLETED", "ABSENT"},
    "COMPLETED": set(),
    "ABSENT": set(),
    "CANCELLED": set(),
    "RESCHEDULED": set(),
}

ALLOWED_TRANSITIONS = VALID_TRANSITIONS


def transition(
    db: Session,
    exam_id: uuid.UUID,
    to_state: str,
    actor_request=None,
    reason: str = "",
) -> Examination:
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise ValueError("exam not found")
    allowed = ALLOWED_TRANSITIONS.get(exam.operational_state, set())
    if to_state not in allowed:
        raise ValueError(
            f"invalid transition {exam.operational_state} -> {to_state}; allowed: {sorted(allowed)}"
        )
    if to_state in ("CANCELLED", "RESCHEDULED"):
        release_exam_reservations(db, exam.id)
    exam.operational_state = to_state
    db.flush()
    audit(db, actor_request, f"exam.{to_state.lower()}", "examination", exam.id,
          {"reason": reason})
    return exam


def reschedule(
    db: Session,
    exam_id: uuid.UUID,
    new_start: datetime,
    new_end: datetime | None = None,
    reason: str = "",
    actor_request=None,
) -> Examination:
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise ValueError("exam not found")
    if exam.operational_state in ("COMPLETED", "LIVE"):
        raise ValueError("cannot reschedule a live/completed exam")
    duration = exam.end_utc - exam.start_utc
    new_end = new_end or (new_start + duration)
    if new_end <= new_start:
        raise ValueError("invalid interval")
    prior_state = exam.operational_state
    release_exam_reservations(db, exam.id)
    db.add(ExamScheduleRevision(
        exam_id=exam.id,
        prior_start=exam.start_utc,
        prior_end=exam.end_utc,
        new_start=new_start,
        new_end=new_end,
        reason=reason,
        at=datetime.now(UTC),
    ))
    exam.start_utc = new_start
    exam.end_utc = new_end
    exam.operational_state = "SCHEDULED" if prior_state != "RESCHEDULED" else prior_state
    db.flush()
    audit(db, actor_request, "exam.rescheduled", "examination", exam.id,
          {"new_start": new_start.isoformat(), "reason": reason})
    return exam


def readiness(
    db: Session,
    exam_id: uuid.UUID,
    participant_type: str,
    source: str,
    state: str,
    detail: dict | None = None,
    actor_request=None,
) -> str:
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise ValueError("exam not found")
    from app.models.ops import ReadinessCheck
    db.add(ReadinessCheck(
        exam_id=exam.id,
        participant_type=participant_type,
        source=source,
        checked_at=datetime.now(UTC),
        state=state,
        detail=detail or {},
    ))
    exam_states = [
        r.state for r in db.execute(
            select(ReadinessCheck.state).where(ReadinessCheck.exam_id == exam.id)
        ).scalars().all()
    ]
    if "NOT_READY" in exam_states:
        outcome = "NOT_READY"
    elif "ATTENTION" in exam_states or "UNKNOWN" in exam_states:
        outcome = "ATTENTION"
    elif exam_states and all(s == "READY" for s in exam_states):
        outcome = "READY"
    else:
        outcome = "UNKNOWN"
    audit(db, actor_request, "exam.readiness_recorded", "examination", exam.id,
          {"participant": participant_type, "state": state})
    return outcome

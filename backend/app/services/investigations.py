"""Repeated failure investigations (M17) — blueprint §7.4."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.ops import Examination
from app.models.quality import (
    ExamRecordingLink,
    FailureInvestigation,
    InvestigationAttempt,
    InvestigationEvidence,
    Recording,
)
from app.services.notifications import notify_roles


def attempt_order_key(exam: Examination):
    return (exam.start_utc, exam.id)


def verified_attempt_sequence(db: Session, student_id: uuid.UUID) -> list[dict]:
    """Actual chronology; cancels/non-attempts excluded from ordinal (§7.4)."""
    exams = db.execute(
        select(Examination)
        .where(Examination.student_id == student_id)
        .order_by(Examination.start_utc, Examination.id)
    ).scalars().all()
    out = []
    for exam in exams:
        if exam.operational_state in ("CANCELLED",):
            continue
        if exam.official_outcome in ("NONE", "NOT_APPLICABLE"):
            continue
        out.append({"exam": exam, "outcome": exam.official_outcome})
    return out


def active_case(db: Session, student_id: uuid.UUID) -> FailureInvestigation | None:
    return db.execute(
        select(FailureInvestigation)
        .where(
            FailureInvestigation.student_id == student_id,
            FailureInvestigation.state.notin_(["CLOSED"]),
        )
        .order_by(FailureInvestigation.created_at.desc())
    ).scalars().first()


def on_result_revision(db: Session, exam: Examination, status: str, result_revision_id: uuid.UUID,
                       actor_request=None) -> FailureInvestigation | None:
    """Third consecutive verified failure opens exactly one case (unique case key prevents
    duplicates on retry); subsequent failures append to the active case; pass resets."""
    if status == "PASSED":
        exam.official_outcome = "PASSED"
        db.flush()
        return None
    if status != "FAILED":
        return None
    exam.official_outcome = "FAILED"
    db.flush()
    sequence = verified_attempt_sequence(db, exam.student_id)
    idx = next(i for i, item in enumerate(sequence) if item["exam"].id == exam.id)
    # Walk back to find the verified consecutive failure streak containing this exam.
    streak = [exam.id]
    j = idx - 1
    while j >= 0 and sequence[j]["outcome"] == "FAILED":
        streak.insert(0, sequence[j]["exam"].id)
        j -= 1
    if len(streak) < 3:
        return None

    anchor = streak[-1]
    existing = db.execute(
        select(FailureInvestigation).where(
            FailureInvestigation.student_id == exam.student_id,
            FailureInvestigation.streak_anchor_exam_id == anchor,
        )
    ).scalar_one_or_none()
    if existing:
        _append_attempt(db, existing, exam)
        return existing

    case = FailureInvestigation(
        student_id=exam.student_id,
        streak_anchor_exam_id=anchor,
        streak_start_exam_id=streak[0],
        state="OPEN",
        trigger_result_id=result_revision_id,
    )
    db.add(case)
    db.flush()
    for exam_id in streak:
        _append_attempt(db, case, db.get(Examination, exam_id))
    notify_roles(db,
                 event_key=f"investigation.opened:{case.id}",
                 roles=["CEO", "RIS_MANAGER", "ADMIN"],
                 subject=f"Three consecutive failures — case opened ({case.id.hex[:8]})",
                 body="A student has three consecutive verified official failures. "
                      "All three recordings will be analyzed; evidence labelled observed/"
                      "possible/uncertain/unavailable. Do not infer root cause without evidence.",
                 template_code="INVESTIGATION_OPENED",
                 actor_request=actor_request)
    audit(db, actor_request, "investigation.opened", "failure_investigation", case.id,
          {"streak": [str(e) for e in streak]})
    return case


def _append_attempt(db: Session, case: FailureInvestigation, exam: Examination) -> InvestigationAttempt:
    attempt = db.execute(
        select(InvestigationAttempt).where(
            InvestigationAttempt.case_id == case.id,
            InvestigationAttempt.exam_id == exam.id,
        )
    ).scalar_one_or_none()
    if attempt:
        return attempt
    link = db.execute(
        select(ExamRecordingLink).where(ExamRecordingLink.exam_id == exam.id)
    ).scalars().first()
    recording_status = "UNKNOWN"
    if link is not None:
        rec = db.get(Recording, link.recording_id)
        recording_status = rec.status if rec else "UNKNOWN"
    attempt = InvestigationAttempt(
        case_id=case.id,
        exam_id=exam.id,
        recording_status=recording_status,
        review_status="PENDING",
    )
    db.add(attempt)
    db.flush()
    return attempt


def add_evidence(
    db: Session,
    case_id: uuid.UUID,
    *,
    source_type: str,
    source_id: str,
    observation: str,
    certainty: str = "OBSERVED",
    actor_request=None,
) -> InvestigationEvidence:
    if certainty not in ("OBSERVED", "POSSIBLE", "UNCERTAIN", "UNAVAILABLE"):
        raise ValueError("certainty must be OBSERVED/POSSIBLE/UNCERTAIN/UNAVAILABLE")
    ev = InvestigationEvidence(
        case_id=case_id,
        source_type=source_type,
        source_id=source_id,
        observation=observation,
        certainty=certainty,
    )
    db.add(ev)
    db.flush()
    audit(db, actor_request, "investigation.evidence_added", "investigation_evidence",
          ev.id, {"certainty": certainty, "source_type": source_type})
    return ev


def assign_case(db: Session, case_id: uuid.UUID, owner_id: uuid.UUID, actor_request=None):
    case = db.get(FailureInvestigation, case_id)
    if case is None:
        raise ValueError("case not found")
    case.owner_id = owner_id
    case.state = "ASSIGNED"
    db.flush()
    audit(db, actor_request, "investigation.assigned", "failure_investigation", case.id,
          {"owner": str(owner_id)})
    return case


def resolve_case(db: Session, case_id: uuid.UUID, resolution: str, actor_request=None):
    case = db.get(FailureInvestigation, case_id)
    if case is None:
        raise ValueError("case not found")
    case.state = "CLOSED"
    case.resolution = resolution
    db.flush()
    audit(db, actor_request, "investigation.resolved", "failure_investigation", case.id, {})
    return case


def supersede_case(db: Session, case_id: uuid.UUID, reason: str, actor_request=None):
    """A corrected result may invalidate the trigger — mark superseded, never delete."""
    case = db.get(FailureInvestigation, case_id)
    if case is None:
        raise ValueError("case not found")
    case.state = "REOPENED" if "reopen" in reason.lower() else "CLOSED"
    case.resolution = f"superseded: {reason}"
    db.flush()
    return case

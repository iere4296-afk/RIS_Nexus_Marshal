"""Deterministic eligibility & assignment (M05) — blueprint §7.3.

Hard filters first, then explainable weighted ranking. An LLM never selects an
otherwise-ineligible linguist. Database-level reservation guards live in
`reservations.py` (EXCLUDE constraint + pooled-capacity locks).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ops import Examination, ResourceReservation
from app.models.quality import ReassignmentExclusion
from app.models.registry import (
    Linguist,
    LinguistLeave,
    LinguistQualification,
    LinguistWorkHours,
)

DEFAULT_WEIGHTS = {
    "qa_quality": 0.35,
    "reliability": 0.25,
    "punctuality": 0.20,
    "workload": 0.15,
    "flexibility": 0.05,
}


def parse_weights(raw: str) -> dict[str, float]:
    weights = {}
    for part in (raw or "").split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            try:
                weights[k.strip()] = float(v) / 100.0
            except ValueError:
                continue
    return weights or DEFAULT_WEIGHTS


@dataclass
class EligibilityDecision:
    linguist_id: uuid.UUID
    eligible: bool
    failed_constraints: list[str] = field(default_factory=list)
    ranking_components: dict[str, float] = field(default_factory=dict)
    score: float = 0.0
    rank: int = 0


def _local_work_intervals(linguist: Linguist, weekday: int, day: date) -> list[tuple[datetime, datetime]]:
    """All (start,end) UTC intervals this linguist works on `weekday` for `day` in their zone."""
    return []


def within_working_hours(db: Session, linguist: Linguist, start_utc: datetime, end_utc: datetime) -> bool:
    """Check the entire buffered interval is covered by work hours in the linguist's IANA zone."""
    zone = ZoneInfo(linguist.timezone or "Asia/Dubai")
    cursor = start_utc.astimezone(zone).date()
    last = (end_utc - timedelta(seconds=1)).astimezone(zone).date()
    while cursor <= last:
        hours = db.execute(
            select(LinguistWorkHours).where(
                LinguistWorkHours.linguist_id == linguist.id,
                LinguistWorkHours.weekday == cursor.weekday(),
            )
        ).scalars().all()
        if not hours:
            return False
        covered = False
        for h in hours:
            sh, sm = (int(p) for p in h.start_local.split(":"))
            eh, em = (int(p) for p in h.end_local.split(":"))
            ws = datetime(cursor.year, cursor.month, cursor.day, sh, sm, tzinfo=zone)
            if eh < sh:  # overnight shift
                nxt = cursor + timedelta(days=1)
                we = datetime(nxt.year, nxt.month, nxt.day, eh, em, tzinfo=zone)
            else:
                we = datetime(cursor.year, cursor.month, cursor.day, eh, em, tzinfo=zone)
            ws_utc, we_utc = ws.astimezone(UTC), we.astimezone(UTC)
            if ws_utc <= start_utc and end_utc <= we_utc:
                covered = True
                break
        if not covered:
            return False
        cursor += timedelta(days=1)
    return True


def on_approved_leave(db: Session, linguist_id: uuid.UUID, start_utc: datetime, end_utc: datetime) -> bool:
    rows = db.execute(
        select(LinguistLeave).where(
            LinguistLeave.linguist_id == linguist_id,
            LinguistLeave.approved_status == "APPROVED",
            LinguistLeave.start_utc < end_utc,
            LinguistLeave.end_utc > start_utc,
        )
    ).scalars().first()
    return rows is not None


def has_reservation_conflict(db: Session, linguist_id: uuid.UUID, start_utc: datetime, end_utc: datetime,
                             exam_id: uuid.UUID | None = None) -> bool:
    q = select(ResourceReservation).where(
        ResourceReservation.resource_type == "LINGUIST_SLOT",
        ResourceReservation.resource_id == linguist_id,
        ResourceReservation.state.in_(["HELD", "CONFIRMED"]),
        ResourceReservation.starts_at < end_utc,
        ResourceReservation.ends_at > start_utc,
    )
    if exam_id:
        q = q.where(ResourceReservation.exam_id != exam_id)
    return db.execute(q).scalars().first() is not None


def excluded_for_student(db: Session, linguist_id: uuid.UUID, student_id: uuid.UUID) -> bool:
    row = db.execute(
        select(ReassignmentExclusion).where(
            ReassignmentExclusion.linguist_id == linguist_id,
            ReassignmentExclusion.student_id == student_id,
            ReassignmentExclusion.state == "ACTIVE",
        )
    ).scalars().first()
    return row is not None


def evaluate_linguist(
    db: Session,
    exam: Examination,
    linguist: Linguist,
    exam_type_id: uuid.UUID,
    language_id: uuid.UUID,
    on_date: date,
    weights: dict[str, float] | None = None,
) -> EligibilityDecision:
    failed: list[str] = []
    w = weights or parse_weights(settings.eligibility_weights)

    if linguist.status != "ACTIVE" or linguist.approval_state != "APPROVED":
        failed.append("NOT_ACTIVE_APPROVED")
    qual = db.execute(
        select(LinguistQualification).where(
            LinguistQualification.linguist_id == linguist.id,
            LinguistQualification.language_id == language_id,
            LinguistQualification.exam_type_id == exam_type_id,
            LinguistQualification.status == "VERIFIED",
        )
    ).scalars().first()
    if qual is None:
        failed.append("NO_VERIFIED_QUALIFICATION")
    else:
        if qual.valid_from and on_date < qual.valid_from:
            failed.append("QUALIFICATION_NOT_YET_VALID")
        if qual.valid_to and on_date > qual.valid_to:
            failed.append("QUALIFICATION_EXPIRED")

    if not within_working_hours(db, linguist, exam.start_utc, exam.end_utc):
        failed.append("OUTSIDE_WORKING_HOURS")
    if on_approved_leave(db, linguist.id, exam.start_utc, exam.end_utc):
        failed.append("ON_LEAVE")
    if has_reservation_conflict(db, linguist.id, exam.start_utc, exam.end_utc, exam.id):
        failed.append("RESERVATION_CONFLICT")
    if excluded_for_student(db, linguist.id, exam.student_id):
        failed.append("REASSIGNMENT_EXCLUSION")

    max_load = max((lg.assignments_30d for lg in db.query(Linguist).all()), default=0)
    workload_norm = 1.0 - (linguist.assignments_30d / (max_load + 1))
    components = {
        "qa_quality": float(linguist.qa_quality) / 5.0,
        "reliability": float(linguist.reliability) / 5.0,
        "punctuality": float(linguist.punctuality) / 5.0,
        "workload": workload_norm,
        "flexibility": 1.0,
    }
    score = sum(w.get(k, 0) * components.get(k, 0) for k in w) if not failed else 0.0
    return EligibilityDecision(
        linguist_id=linguist.id,
        eligible=not failed,
        failed_constraints=failed,
        ranking_components=components,
        score=round(score, 4),
    )


def rank_candidates(db: Session, exam: Examination, decisions: list[EligibilityDecision],
                    weights: dict[str, float] | None = None) -> list[EligibilityDecision]:
    eligible = [d for d in decisions if d.eligible]
    eligible.sort(key=lambda d: (-d.score, d.linguist_id))
    for i, d in enumerate(eligible, start=1):
        d.rank = i
    return eligible


def evaluate_exam(db: Session, exam: Examination) -> dict:
    linguists = db.execute(select(Linguist)).scalars().all()
    decisions = [
        evaluate_linguist(db, exam, lg, exam.exam_type_id, exam.language_id,
                          exam.start_utc.date())
        for lg in linguists
    ]
    ranked = rank_candidates(db, exam, decisions)
    return {
        "exam_id": str(exam.id),
        "exam_ref": exam.exam_ref,
        "policy_version": "eligibility-v1",
        "candidates": [
            {
                "linguist_id": str(d.linguist_id),
                "eligible": d.eligible,
                "failed_constraints": d.failed_constraints,
                "ranking_components": d.ranking_components,
                "score": d.score,
                "rank": d.rank,
            }
            for d in sorted(decisions, key=lambda d: (not d.eligible, -d.score, str(d.linguist_id)))
        ],
        "eligible_count": len(ranked),
    }

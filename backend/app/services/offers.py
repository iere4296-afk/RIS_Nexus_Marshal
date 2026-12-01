"""Offer & confirmation management (M07) — expiring single-use secure links."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.ops import Assignment, AssignmentOffer, Examination
from app.services.timeutil import dubai_local

TOKEN_TTL_HOURS = 48


def create_assignment(
    db: Session,
    exam: Examination,
    linguist_id: uuid.UUID,
    role: str = "PRIMARY",
    policy_version: str = "eligibility-v1",
    reason: str = "",
    actor_request=None,
) -> Assignment:
    assignment = Assignment(
        exam_id=exam.id,
        linguist_id=linguist_id,
        role=role,
        state="OFFERED",
        policy_version=policy_version,
        reason=reason,
    )
    db.add(assignment)
    db.flush()
    audit(db, actor_request, "assignment.created", "assignment", assignment.id,
          {"linguist_id": str(linguist_id), "role": role, "reason": reason})
    return assignment


def create_offer(
    db: Session,
    assignment: Assignment,
    expires_hours: int = TOKEN_TTL_HOURS,
    actor_request=None,
) -> AssignmentOffer:
    raw_token = secrets.token_urlsafe(24)
    offer = AssignmentOffer(
        assignment_id=assignment.id,
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(hours=expires_hours),
        state="SENT",
    )
    db.add(offer)
    exam = db.get(Examination, assignment.exam_id)
    exam.operational_state = "AWAITING_CONFIRMATION"
    db.flush()
    audit(db, actor_request, "offer.created", "assignment_offer", offer.id,
          {"assignment_id": str(assignment.id), "expires_at": offer.expires_at.isoformat()})
    return offer


def resolve_token(db: Session, raw_token: str) -> AssignmentOffer | None:
    return db.execute(
        select(AssignmentOffer).where(
            AssignmentOffer.token_hash == hashlib.sha256(raw_token.encode()).hexdigest()
        )
    ).scalar_one_or_none()


def respond_to_offer(
    db: Session,
    raw_token: str,
    decision: str,
    reply_raw: str = "",
    actor_request=None,
) -> dict:
    """GET confirms token validity; POST records ACCEPT/DECLINE with expiry enforcement."""
    offer = resolve_token(db, raw_token)
    if offer is None:
        raise ValueError("unknown offer token")
    assignment = db.get(Assignment, offer.assignment_id)
    exam = db.get(Examination, assignment.exam_id)
    now = datetime.now(UTC)

    if decision.upper() == "ACCEPT":
        if offer.state in ("EXPIRED", "REVOKED"):
            raise ValueError(f"offer is {offer.state}; cannot accept")
        if offer.expires_at < now:
            offer.state = "EXPIRED"
            db.flush()
            raise ValueError("offer expired")
        if offer.state == "ACCEPTED":
            return {"state": "ACCEPTED", "already": True}
        offer.state = "ACCEPTED"
        offer.response_at = now
        offer.reply_raw = reply_raw[:4000]
        offer.classification = "ACCEPT"
        assignment.state = "ACCEPTED"
        exam.operational_state = "CONFIRMED"
    elif decision.upper() == "DECLINE":
        offer.state = "DECLINED"
        offer.response_at = now
        offer.reply_raw = reply_raw[:4000]
        offer.classification = "DECLINE"
        assignment.state = "DECLINED"
        exam.operational_state = "SCHEDULED"
    else:
        raise ValueError("decision must be ACCEPT or DECLINE")
    db.flush()
    audit(db, actor_request, f"offer.{decision.lower()}ed", "assignment_offer", offer.id, {})
    return {
        "state": offer.state,
        "exam_ref": exam.exam_ref,
        "start_utc": exam.start_utc.isoformat(),
        "responded_at": dubai_local(now).isoformat(),
    }


def expire_stale_offers(db: Session) -> int:
    now = datetime.now(UTC)
    stale = db.execute(
        select(AssignmentOffer).where(
            AssignmentOffer.state == "SENT", AssignmentOffer.expires_at < now
        )
    ).scalars().all()
    for offer in stale:
        offer.state = "EXPIRED"
        assignment = db.get(Assignment, offer.assignment_id)
        if assignment.state == "OFFERED":
            assignment.state = "EXPIRED"
    return len(stale)

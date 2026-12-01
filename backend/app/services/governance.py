"""Data governance & retention (M32) — policy evaluation, legal holds.

Retention evaluation only FLAGS records as EXPIRE_ELIGIBLE; nothing is ever
deleted automatically. Records under an ACTIVE legal hold are always exempt.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import LegalHold, RetentionPolicy
from app.models.quality import Recording

IMPLEMENTED_CLASSES = {"RECORDINGS"}


def create_policy(db: Session, data_class: str, duration_days: int, approval: str = "",
                  actor_request=None) -> RetentionPolicy:
    if data_class not in IMPLEMENTED_CLASSES:
        raise ValueError(f"data_class must be one of {sorted(IMPLEMENTED_CLASSES)}")
    if duration_days <= 0:
        raise ValueError("duration_days must be positive")
    latest = db.execute(
        select(RetentionPolicy).where(RetentionPolicy.data_class == data_class)
        .order_by(RetentionPolicy.version.desc())
    ).scalars().first()
    policy = RetentionPolicy(
        data_class=data_class,
        version=(latest.version + 1) if latest else 1,
        duration_days=duration_days,
        approval=approval,
    )
    db.add(policy)
    db.flush()
    audit(db, actor_request, "governance.policy_created", "retention_policy", policy.id,
          {"data_class": data_class, "version": policy.version,
           "duration_days": duration_days})
    return policy


def latest_policies(db: Session) -> list[RetentionPolicy]:
    out: dict[str, RetentionPolicy] = {}
    for p in db.execute(select(RetentionPolicy).order_by(RetentionPolicy.version)).scalars():
        out[p.data_class] = p
    return list(out.values())


def place_legal_hold(db: Session, entity_type: str, entity_id: str, reason: str,
                     actor_request=None) -> LegalHold:
    if not entity_type or not entity_id:
        raise ValueError("entity_type and entity_id are required")
    hold = LegalHold(entity_type=entity_type, entity_id=str(entity_id), reason=reason,
                     state="ACTIVE")
    db.add(hold)
    db.flush()
    audit(db, actor_request, "governance.legal_hold_placed", entity_type, entity_id,
          {"reason": reason})
    return hold


def release_legal_hold(db: Session, hold_id: uuid.UUID, actor_request=None) -> LegalHold:
    hold = db.get(LegalHold, hold_id)
    if hold is None:
        raise ValueError("legal hold not found")
    hold.state = "RELEASED"
    db.flush()
    audit(db, actor_request, "governance.legal_hold_released", hold.entity_type,
          hold.entity_id, {})
    return hold


def _held_ids(db: Session, entity_type: str) -> set[str]:
    return set(db.execute(
        select(LegalHold.entity_id).where(
            LegalHold.entity_type == entity_type,
            LegalHold.state == "ACTIVE",
        )
    ).scalars().all())


def evaluate_retention(db: Session, now: datetime | None = None, actor_request=None) -> dict:
    """Flag records past their retention window, honoring legal holds. No deletion."""
    now = now or datetime.now(UTC)
    results: dict[str, dict] = {}
    for policy in latest_policies(db):
        if policy.data_class == "RECORDINGS":
            cutoff = now - timedelta(days=policy.duration_days)
            held = _held_ids(db, "recording")
            flagged = 0
            already = 0
            candidates = db.execute(
                select(Recording).where(Recording.retention_state == "KEEP")
            ).scalars().all()
            for rec in candidates:
                detected = rec.detected_at if rec.detected_at.tzinfo else rec.detected_at.replace(tzinfo=UTC)
                if detected >= cutoff:
                    continue
                if str(rec.id) in held:
                    already += 1
                    continue
                rec.retention_state = "EXPIRE_ELIGIBLE"
                flagged += 1
            db.flush()
            results["RECORDINGS"] = {
                "policy_version": policy.version,
                "duration_days": policy.duration_days,
                "flagged_expire_eligible": flagged,
                "protected_by_legal_hold": already,
            }
            if flagged:
                audit(db, actor_request, "governance.retention_flagged", "retention_policy",
                      policy.id, {"flagged": flagged})
    return {"evaluated_at": now.isoformat(), "classes": results,
            "note": "No records deleted; flagged records await approved purge workflow."}

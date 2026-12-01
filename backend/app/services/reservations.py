"""Transactional resource reservations — blueprint §7.3 concurrency contract.

Exclusive resources are protected by the `uq_exclusive_reservation` EXCLUDE constraint;
pooled resources (e.g. Teams accounts) are locked with SELECT ... FOR UPDATE in stable
id order and validated against total capacity. Application pre-checks are never trusted
alone. On serialization failure callers may retry a bounded number of times.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ops import ResourceReservation


def reserve(
    db: Session,
    *,
    exam_id: uuid.UUID,
    resource_type: str,
    resource_id: uuid.UUID,
    starts_at: datetime,
    ends_at: datetime,
    state: str = "HELD",
) -> ResourceReservation:
    res = ResourceReservation(
        exam_id=exam_id,
        resource_type=resource_type,
        resource_id=resource_id,
        starts_at=starts_at,
        ends_at=ends_at,
        state=state,
    )
    db.add(res)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            f"{resource_type} {resource_id} already reserved for an overlapping interval"
        ) from exc
    return res


def reserve_pooled(
    db: Session,
    *,
    exam_id: uuid.UUID,
    resource_type: str,
    pool_ids: list[uuid.UUID],
    starts_at: datetime,
    ends_at: datetime,
    capacity: dict[uuid.UUID, int] | None = None,
    state: str = "HELD",
) -> ResourceReservation:
    """Reserve one unit from a pool with row locks taken in stable id order."""
    for pool_id in sorted(pool_ids, key=lambda u: u.bytes):
        locked = db.execute(
            text(
                "SELECT id FROM resource_reservations "
                "WHERE resource_type = :rt AND resource_id = :rid "
                "AND state IN ('HELD','CONFIRMED') "
                "AND starts_at < :ends AND ends_at > :starts FOR UPDATE"
            ),
            {"rt": resource_type, "rid": str(pool_id), "ends": ends_at, "starts": starts_at},
        ).fetchall()
        cap = (capacity or {}).get(pool_id, 1)
        if len(locked) < cap:
            return reserve(
                db,
                exam_id=exam_id,
                resource_type=resource_type,
                resource_id=pool_id,
                starts_at=starts_at,
                ends_at=ends_at,
                state=state,
            )
    raise ValueError(f"no capacity available in {resource_type} pool") from None


def release_exam_reservations(db: Session, exam_id: uuid.UUID) -> int:
    rows = db.execute(
        text(
            "UPDATE resource_reservations SET state='RELEASED' "
            "WHERE exam_id=:eid AND state IN ('HELD','CONFIRMED') RETURNING id"
        ),
        {"eid": str(exam_id)},
    ).fetchall()
    return len(rows)

"""Communications & alerts (M26) — deduplicated notifications with no-send demo mode."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.iam import CommunicationAttempt, Notification, RoleAssignment

ROLE_RECIPIENT_CODES = {
    "CEO": "CEO",
    "RIS_MANAGER": "RIS_MANAGER",
    "ADMIN": "ADMIN",
    "FINANCE": "FINANCE",
}


def notify_roles(
    db: Session,
    *,
    event_key: str,
    roles: list[str],
    subject: str,
    body: str,
    template_code: str = "GENERIC",
    channel: str = "IN_APP",
    actor_request=None,
) -> int:
    """One deduplicated notification per case/recipient (§7.4)."""
    created = 0
    for role in roles:
        user_ids = db.execute(
            select(RoleAssignment.user_id).where(RoleAssignment.role_code == role)
        ).scalars().all()
        for uid in set(user_ids):
            exists = db.execute(
                select(Notification.id).where(
                    Notification.event_key == event_key,
                    Notification.recipient_id == uid,
                    Notification.channel == channel,
                )
            ).scalar_one_or_none()
            if exists:
                continue
            db.add(Notification(
                event_key=event_key,
                recipient_id=uid,
                recipient_role=role,
                channel=channel,
                template_code=template_code,
                subject=subject,
                body=body,
                status="SENT" if settings.no_send_mode else "QUEUED",
            ))
            created += 1
    db.flush()
    return created


def notify_user(
    db: Session,
    *,
    event_key: str,
    recipient_id: uuid.UUID,
    subject: str,
    body: str,
    template_code: str = "GENERIC",
    channel: str = "EMAIL",
    actor_request=None,
) -> Notification | None:
    exists = db.execute(
        select(Notification).where(
            Notification.event_key == event_key,
            Notification.recipient_id == recipient_id,
            Notification.channel == channel,
        )
    ).scalar_one_or_none()
    if exists:
        return None
    n = Notification(
        event_key=event_key,
        recipient_id=recipient_id,
        channel=channel,
        template_code=template_code,
        subject=subject,
        body=body,
        status="SENT" if settings.no_send_mode else "QUEUED",
    )
    db.add(n)
    db.flush()
    db.add(CommunicationAttempt(
        notification_id=n.id,
        channel=channel,
        state="SIMULATED_NO_SEND" if settings.no_send_mode else "QUEUED",
        detail="demo no-send mode: delivery not attempted",
    ))
    return n


def list_for_user(db: Session, user_id: uuid.UUID, limit: int = 100) -> list[Notification]:
    return list(
        db.execute(
            select(Notification)
            .where(Notification.recipient_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        ).scalars().all()
    )

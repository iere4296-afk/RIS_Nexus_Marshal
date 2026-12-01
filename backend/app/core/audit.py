from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.iam import AuditEvent


def audit(
    db: Session,
    request: Request | None,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID,
    safe_change: dict[str, Any] | None = None,
    correlation_id: str = "",
) -> None:
    user = getattr(request.state, "user", None) if request is not None else None
    db.add(
        AuditEvent(
            actor_id=getattr(user, "id", None),
            actor_label=getattr(user, "email", "system"),
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            safe_change=safe_change or {},
            correlation_id=correlation_id or uuid.uuid4().hex[:12],
        )
    )

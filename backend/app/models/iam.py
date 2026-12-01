from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import PkMixin, TsMixin, jsonb


class Organization(PkMixin, TsMixin):
    __tablename__ = "organizations"
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Dubai")
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE")


class User(PkMixin, TsMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("identity_issuer", "identity_subject"),)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=True
    )
    identity_issuer: Mapped[str] = mapped_column(String(120), default="local-demo")
    identity_subject: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    linguist_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), nullable=True
    )


class Role(PkMixin):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str] = mapped_column(String(300), default="")


class RoleAssignment(PkMixin):
    __tablename__ = "role_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "role_code", "scope", name="uq_role_assign_grant"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    role_code: Mapped[str] = mapped_column(String(50), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), default="*")
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PolicyVersion(PkMixin):
    __tablename__ = "policy_versions"
    __table_args__ = (UniqueConstraint("key", "version"),)
    key: Mapped[str] = mapped_column(String(100), index=True)
    version: Mapped[int] = mapped_column(Integer)
    approved_by: Mapped[str] = mapped_column(String(200), default="demo-owner")
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload: Mapped[dict] = jsonb(default=dict, nullable=False)


class AuditEvent(PkMixin):
    __tablename__ = "audit_events"
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    actor_label: Mapped[str] = mapped_column(String(200), default="")
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    safe_change: Mapped[dict] = jsonb(default=dict, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)


class ProviderConnection(PkMixin, TsMixin):
    __tablename__ = "provider_connections"
    __table_args__ = (UniqueConstraint("provider", "scope"),)
    provider: Mapped[str] = mapped_column(String(60), index=True)
    scope: Mapped[str] = mapped_column(String(120))
    secret_ref: Mapped[str] = mapped_column(String(200), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(20), default="mock")
    health_state: Mapped[str] = mapped_column(String(32), default="UNKNOWN")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SyncCursor(PkMixin):
    __tablename__ = "sync_cursors"
    __table_args__ = (UniqueConstraint("connection_id", "resource_key"),)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("provider_connections.id")
    )
    resource_key: Mapped[str] = mapped_column(String(120))
    cursor: Mapped[str] = mapped_column(Text, default="")


class OutboxEvent(PkMixin):
    __tablename__ = "outbox_events"
    event_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    payload: Mapped[dict] = jsonb(default=dict, nullable=False)


class Notification(PkMixin, TsMixin):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("event_key", "recipient_id", "channel", name="uq_notification_dedupe"),
    )
    event_key: Mapped[str] = mapped_column(String(200), index=True)
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    recipient_role: Mapped[str] = mapped_column(String(50), default="")
    channel: Mapped[str] = mapped_column(String(30), default="EMAIL")
    template_code: Mapped[str] = mapped_column(String(100), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommunicationAttempt(PkMixin):
    __tablename__ = "communication_attempts"
    notification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notifications.id"), index=True
    )
    channel: Mapped[str] = mapped_column(String(30), default="EMAIL")
    provider_id: Mapped[str] = mapped_column(String(200), default="")
    state: Mapped[str] = mapped_column(String(32), default="QUEUED")
    detail: Mapped[str] = mapped_column(Text, default="")
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ReportSnapshot(PkMixin):
    __tablename__ = "report_snapshots"
    report_type: Mapped[str] = mapped_column(String(60), index=True)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metric_version: Mapped[str] = mapped_column(String(40), default="v1")
    scope: Mapped[str] = mapped_column(String(120), default="")
    data: Mapped[dict] = jsonb(default=dict, nullable=False)


class Job(PkMixin, TsMixin):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_queue", "state", "next_run_at"),)
    type: Mapped[str] = mapped_column(String(100), index=True)
    payload: Mapped[dict] = jsonb(default=dict, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    last_error: Mapped[str] = mapped_column(Text, default="")


class JobAttempt(PkMixin):
    __tablename__ = "job_attempts"
    __table_args__ = (UniqueConstraint("job_id", "attempt_no"),)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id"), index=True
    )
    attempt_no: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str] = mapped_column(String(200), default="")


class MigrationBatch(PkMixin, TsMixin):
    __tablename__ = "migration_batches"
    __table_args__ = (UniqueConstraint("source_hash", "mode"),)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(20), default="DRY_RUN")
    status: Mapped[str] = mapped_column(String(24), default="STAGED", index=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    approved_by: Mapped[str] = mapped_column(String(200), default="")


class MigrationRow(PkMixin):
    __tablename__ = "migration_rows"
    __table_args__ = (UniqueConstraint("batch_id", "row_no"),)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("migration_batches.id"), index=True
    )
    row_no: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = jsonb(default=dict, nullable=False)
    mapping_state: Mapped[str] = mapped_column(String(24), default="STAGED", index=True)
    target_ref: Mapped[str] = mapped_column(String(80), default="")
    issue: Mapped[str] = mapped_column(Text, default="")


class RetentionPolicy(PkMixin):
    __tablename__ = "retention_policies"
    __table_args__ = (UniqueConstraint("data_class", "version"),)
    data_class: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    duration_days: Mapped[int] = mapped_column(Integer, default=365)
    approval: Mapped[str] = mapped_column(String(200), default="")


class LegalHold(PkMixin, TsMixin):
    __tablename__ = "legal_holds"
    entity_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(24), default="ACTIVE")

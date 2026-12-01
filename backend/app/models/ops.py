from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import text

from app.models.base import PkMixin, TsMixin, jsonb

BOOKING_INTENT = ("NEW", "RESCHEDULE", "CANCEL")
BOOKING_STATE = ("RECEIVED", "PARSED", "NEEDS_REVIEW", "APPROVED", "DUPLICATE", "REJECTED")
EXAM_STATE = (
    "SCHEDULED",
    "AWAITING_CONFIRMATION",
    "CONFIRMED",
    "READY",
    "LIVE",
    "COMPLETED",
    "ABSENT",
    "CANCELLED",
    "RESCHEDULED",
)
ASSIGNMENT_STATE = (
    "OFFERED",
    "ACCEPTED",
    "DECLINED",
    "EXPIRED",
    "REVOKED",
    "REPLACED",
    "COMPLETED",
)
ASSET_STATE = ("IN_STOCK", "ASSIGNED", "MAINTENANCE", "LOST", "RETIRED")
RESERVATION_TYPE = ("LINGUIST_SLOT", "DEVICE", "TEAMS_ACCOUNT", "STAFF", "ROOM")


class StaffShift(PkMixin):
    __tablename__ = "staff_shifts"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column(Integer, default=4)
    status: Mapped[str] = mapped_column(String(24), default="PLANNED")


class TeamsAccount(PkMixin, TsMixin):
    __tablename__ = "teams_accounts"
    principal_ref: Mapped[str] = mapped_column(String(200), unique=True)
    tenant_ref: Mapped[str] = mapped_column(String(200), default="")
    display_name: Mapped[str] = mapped_column(String(200), default="")
    type: Mapped[str] = mapped_column(String(40), default="CALL_ACCOUNT")
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE")
    capacity: Mapped[int] = mapped_column(Integer, default=1)


class Asset(PkMixin, TsMixin):
    __tablename__ = "assets"
    asset_tag: Mapped[str] = mapped_column(String(60), unique=True)
    model: Mapped[str] = mapped_column(String(120), default="")
    serial: Mapped[str] = mapped_column(String(120), default="")
    imei: Mapped[str] = mapped_column(String(40), default="")
    mdm_ref: Mapped[str] = mapped_column(String(200), default="")
    mdm_enrolled: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(24), default="IN_STOCK", index=True)
    teams_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams_accounts.id"), nullable=True
    )


class AssetAssignment(PkMixin):
    __tablename__ = "asset_assignments"
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id"), index=True
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), index=True
    )
    teams_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams_accounts.id"), nullable=True
    )
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssetHealthSample(PkMixin):
    __tablename__ = "asset_health_samples"
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id"), index=True
    )
    source: Mapped[str] = mapped_column(String(40), default="MANUAL")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    metrics: Mapped[dict] = jsonb(default=dict, nullable=False)
    freshness: Mapped[str] = mapped_column(String(24), default="FRESH")


class AssetInspection(PkMixin):
    __tablename__ = "asset_inspections"
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id"), index=True
    )
    inspector_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checks: Mapped[dict] = jsonb(default=dict, nullable=False)
    result: Mapped[str] = mapped_column(String(24), default="PASS")
    notes: Mapped[str] = mapped_column(Text, default="")


class MaintenanceOrder(PkMixin, TsMixin):
    __tablename__ = "maintenance_orders"
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id"), index=True
    )
    issue: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="OPEN", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BookingMessage(PkMixin, TsMixin):
    __tablename__ = "booking_messages"
    __table_args__ = (UniqueConstraint("mailbox_id", "provider_message_id"),)
    mailbox_id: Mapped[str] = mapped_column(String(200), default="demo-inbox")
    provider_message_id: Mapped[str] = mapped_column(String(200), index=True)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    sender: Mapped[str] = mapped_column(String(320), default="")
    subject: Mapped[str] = mapped_column(String(400), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attachment_meta: Mapped[dict] = jsonb(default=dict, nullable=False)


class BookingCandidate(PkMixin, TsMixin):
    __tablename__ = "booking_candidates"
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("booking_messages.id"), index=True
    )
    intent: Mapped[str] = mapped_column(String(20), default="NEW")
    extracted: Mapped[dict] = jsonb(default=dict, nullable=False)
    parse_method: Mapped[str] = mapped_column(String(40), default="TEMPLATE")
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=1)
    validation_state: Mapped[str] = mapped_column(String(24), default="VALID", index=True)
    validation_issues: Mapped[dict] = jsonb(default=dict, nullable=False)
    state: Mapped[str] = mapped_column(String(24), default="PARSED", index=True)
    duplicate_of_exam_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), nullable=True
    )


class Examination(PkMixin, TsMixin):
    __tablename__ = "examinations"
    __table_args__ = (
        CheckConstraint("end_utc > start_utc", name="exam_interval"),
        Index("ix_examinations_window", "start_utc", "centre_id"),
    )
    exam_ref: Mapped[str] = mapped_column(String(64), unique=True)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id"), index=True
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), index=True
    )
    language_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("languages.id"), index=True
    )
    exam_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exam_types.id"), index=True
    )
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    operational_state: Mapped[str] = mapped_column(String(24), default="SCHEDULED", index=True)
    attempt_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    official_outcome: Mapped[str] = mapped_column(String(24), default="UNKNOWN", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class ExamSourceLink(PkMixin):
    __tablename__ = "exam_source_links"
    __table_args__ = (UniqueConstraint("exam_id", "external_booking_ref", "source_revision"),)
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("booking_messages.id"), nullable=True
    )
    external_booking_ref: Mapped[str] = mapped_column(String(120), default="")
    source_revision: Mapped[int] = mapped_column(Integer, default=1)


class ExamScheduleRevision(PkMixin):
    __tablename__ = "exam_schedule_revisions"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    prior_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prior_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    new_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    new_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(300), default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class Assignment(PkMixin, TsMixin):
    __tablename__ = "assignments"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="PRIMARY")
    state: Mapped[str] = mapped_column(String(24), default="OFFERED", index=True)
    policy_version: Mapped[str] = mapped_column(String(60), default="")
    reason: Mapped[str] = mapped_column(String(300), default="")
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assignments.id"), nullable=True
    )


class ResourceReservation(PkMixin, TsMixin):
    __tablename__ = "resource_reservations"
    __table_args__ = (
        Index(
            "ix_reservations_active_window",
            "resource_type",
            "resource_id",
            "starts_at",
            "ends_at",
            postgresql_where=text("state IN ('HELD','CONFIRMED')"),
        ),
        CheckConstraint("ends_at > starts_at", name="reservation_interval"),
    )
    resource_type: Mapped[str] = mapped_column(String(30), index=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(20), default="HELD", index=True)


class AssignmentOffer(PkMixin, TsMixin):
    __tablename__ = "assignment_offers"
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assignments.id"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    state: Mapped[str] = mapped_column(
        String(24), default="SENT", index=True
    )  # SENT ACCEPTED DECLINED EXPIRED REVOKED
    response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reply_raw: Mapped[str] = mapped_column(Text, default="")
    classification: Mapped[str] = mapped_column(String(40), default="")


class ReadinessCheck(PkMixin):
    __tablename__ = "readiness_checks"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    participant_type: Mapped[str] = mapped_column(String(40), default="DEVICE")
    source: Mapped[str] = mapped_column(String(40), default="MANUAL")
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(24), default="UNKNOWN")
    detail: Mapped[dict] = jsonb(default=dict, nullable=False)


class TeamsSession(PkMixin, TsMixin):
    __tablename__ = "teams_sessions"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    teams_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams_accounts.id"), nullable=True
    )
    calendar_event_ref: Mapped[str] = mapped_column(String(200), default="")
    meeting_ref: Mapped[str] = mapped_column(String(200), default="")
    call_ref: Mapped[str] = mapped_column(String(200), default="")
    mode: Mapped[str] = mapped_column(String(30), default="DIRECT_CALL")
    observed_state: Mapped[str] = mapped_column(String(30), default="NOT_STARTED")
    recording_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Incident(PkMixin, TsMixin):
    __tablename__ = "incidents"
    exam_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), nullable=True, index=True
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assets.id"), nullable=True, index=True
    )
    centre_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(60), default="GENERAL")
    severity: Mapped[str] = mapped_column(String(20), default="MEDIUM")
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="OPEN", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

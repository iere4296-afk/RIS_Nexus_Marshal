from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import PkMixin, TsMixin

LINGUIST_STATUS = ("CANDIDATE", "ACTIVE", "SUSPENDED", "RETIRED")


class Student(PkMixin, TsMixin):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("authority", "tfn"),)
    authority: Mapped[str] = mapped_column(String(40), default="RTA")
    tfn: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    history_completeness: Mapped[str] = mapped_column(String(24), default="PARTIAL")
    notes: Mapped[str] = mapped_column(Text, default="")


class StudentAlias(PkMixin):
    __tablename__ = "student_aliases"
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id"), index=True
    )
    alias: Mapped[str] = mapped_column(String(200), index=True)
    source: Mapped[str] = mapped_column(String(60), default="manual")
    approved_by: Mapped[str] = mapped_column(String(200), default="")


class Language(PkMixin):
    __tablename__ = "languages"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    dialect: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE")


class LanguageAlias(PkMixin):
    __tablename__ = "language_aliases"
    __table_args__ = (UniqueConstraint("normalized_alias", "language_id"),)
    normalized_alias: Mapped[str] = mapped_column(String(150), index=True)
    language_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("languages.id"), index=True
    )
    approved_by: Mapped[str] = mapped_column(String(200), default="")


class ExamType(PkMixin):
    __tablename__ = "exam_types"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    default_duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=15)
    requires_recording: Mapped[bool] = mapped_column(default=True)


class Centre(PkMixin, TsMixin):
    __tablename__ = "centres"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), nullable=True
    )
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Dubai")
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE")
    district: Mapped[str] = mapped_column(String(100), default="")


class CentreAlias(PkMixin):
    __tablename__ = "centre_aliases"
    __table_args__ = (UniqueConstraint("normalized_alias", "centre_id"),)
    normalized_alias: Mapped[str] = mapped_column(String(200), index=True)
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), index=True
    )
    source: Mapped[str] = mapped_column(String(60), default="manual")
    approved_by: Mapped[str] = mapped_column(String(200), default="")


class CentreContact(PkMixin):
    __tablename__ = "centre_contacts"
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("centres.id"), index=True
    )
    contact: Mapped[str] = mapped_column(String(200), default="")
    channel: Mapped[str] = mapped_column(String(40), default="EMAIL")
    role: Mapped[str] = mapped_column(String(80), default="")


class Linguist(PkMixin, TsMixin):
    __tablename__ = "linguists"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Dubai")
    country: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", index=True)
    approval_state: Mapped[str] = mapped_column(String(24), default="APPROVED")
    qa_quality: Mapped[float] = mapped_column(default=3.0)
    reliability: Mapped[float] = mapped_column(default=3.0)
    punctuality: Mapped[float] = mapped_column(default=3.0)
    assignments_30d: Mapped[int] = mapped_column(Integer, default=0)
    baseline_sample_size: Mapped[int] = mapped_column(Integer, default=0)


class LinguistQualification(PkMixin):
    __tablename__ = "linguist_qualifications"
    __table_args__ = (
        UniqueConstraint("linguist_id", "language_id", "exam_type_id", "valid_from"),
    )
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    language_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("languages.id"), index=True
    )
    exam_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exam_types.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(24), default="VERIFIED")
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class LinguistWorkHours(PkMixin):
    __tablename__ = "linguist_work_hours"
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    weekday: Mapped[int] = mapped_column(Integer)
    start_local: Mapped[str] = mapped_column(String(8), default="09:00")
    end_local: Mapped[str] = mapped_column(String(8), default="18:00")
    zone: Mapped[str] = mapped_column(String(64), default="Asia/Dubai")
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class LinguistLeave(PkMixin):
    __tablename__ = "linguist_leave"
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_status: Mapped[str] = mapped_column(String(24), default="APPROVED")
    reason: Mapped[str] = mapped_column(String(300), default="")

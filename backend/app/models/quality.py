from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import PkMixin, TsMixin, jsonb


class Recording(PkMixin, TsMixin):
    __tablename__ = "recordings"
    __table_args__ = (UniqueConstraint("drive_id", "item_id"),)
    drive_id: Mapped[str] = mapped_column(String(200), index=True)
    item_id: Mapped[str] = mapped_column(String(200), index=True)
    etag: Mapped[str] = mapped_column(String(200), default="")
    owner_ref: Mapped[str] = mapped_column(String(200), default="")
    name: Mapped[str] = mapped_column(String(400), default="")
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="DETECTED", index=True)
    match_state: Mapped[str] = mapped_column(String(30), default="MATCH_REVIEW")
    retention_state: Mapped[str] = mapped_column(String(30), default="KEEP")
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ExamRecordingLink(PkMixin):
    __tablename__ = "exam_recording_links"
    __table_args__ = (UniqueConstraint("exam_id", "recording_id"),)
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    recording_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recordings.id"), index=True
    )
    match_method: Mapped[str] = mapped_column(String(40), default="MANUAL")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    match_state: Mapped[str] = mapped_column(String(24), default="MATCHED")


class TranscriptionJob(PkMixin, TsMixin):
    __tablename__ = "transcription_jobs"
    __table_args__ = (
        UniqueConstraint("recording_id", "source_version", "config_hash", "run_revision"),
    )
    recording_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recordings.id"), index=True
    )
    source_version: Mapped[int] = mapped_column(Integer, default=1)
    config_hash: Mapped[str] = mapped_column(String(64), default="")
    state: Mapped[str] = mapped_column(String(24), default="QUEUED", index=True)
    provider: Mapped[str] = mapped_column(String(60), default="mock")
    run_revision: Mapped[int] = mapped_column(Integer, default=1)
    cost: Mapped[float] = mapped_column(Numeric(10, 4), default=0)
    error_code: Mapped[str] = mapped_column(String(200), default="")


class TranscriptSegment(PkMixin):
    __tablename__ = "transcript_segments"
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcription_jobs.id"), index=True
    )
    speaker_label: Mapped[str] = mapped_column(String(60), default="")
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    original_text: Mapped[str] = mapped_column(Text, default="")
    translation: Mapped[str] = mapped_column(Text, default="")


class QaChecklist(PkMixin, TsMixin):
    __tablename__ = "qa_checklists"
    __table_args__ = (UniqueConstraint("code", "version"),)
    code: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    exam_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exam_types.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), default="DRAFT")
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QaChecklistItem(PkMixin):
    __tablename__ = "qa_checklist_items"
    __table_args__ = (UniqueConstraint("checklist_id", "code"),)
    checklist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_checklists.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(30))
    requirement: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(20), default="MAJOR")
    guidance: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[int] = mapped_column(Integer, default=0)


class QaAssessment(PkMixin, TsMixin):
    __tablename__ = "qa_assessments"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    recording_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recordings.id"), nullable=True
    )
    checklist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_checklists.id")
    )
    model: Mapped[str] = mapped_column(String(80), default="mock-proc-v1")
    provisional_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    review_state: Mapped[str] = mapped_column(String(24), default="PROVISIONAL", index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    certainty_labels: Mapped[dict] = jsonb(default=dict, nullable=False)


class QaFinding(PkMixin):
    __tablename__ = "qa_findings"
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_assessments.id"), index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_checklist_items.id")
    )
    status: Mapped[str] = mapped_column(String(24), default="NOT_ASSESSED")
    evidence_ref: Mapped[str] = mapped_column(String(200), default="")
    start_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    certainty: Mapped[str] = mapped_column(String(24), default="OBSERVED")
    note: Mapped[str] = mapped_column(Text, default="")


class QaReview(PkMixin):
    __tablename__ = "qa_reviews"
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_assessments.id"), index=True
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    decision: Mapped[str] = mapped_column(String(24), default="VERIFIED")
    verified_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class RtaImportBatch(PkMixin, TsMixin):
    __tablename__ = "rta_import_batches"
    __table_args__ = (UniqueConstraint("source_hash", "mode"),)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(300), default="")
    state: Mapped[str] = mapped_column(String(24), default="STAGED", index=True)
    schema_version: Mapped[str] = mapped_column(String(20), default="v1")
    mode: Mapped[str] = mapped_column(String(20), default="DRY_RUN")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    approved_by: Mapped[str] = mapped_column(String(200), default="")


class RtaResultRow(PkMixin):
    __tablename__ = "rta_result_rows"
    __table_args__ = (UniqueConstraint("batch_id", "row_no"),)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rta_import_batches.id"), index=True
    )
    row_no: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = jsonb(default=dict, nullable=False)
    raw_status: Mapped[str] = mapped_column(String(40), default="")
    match_status: Mapped[str] = mapped_column(String(30), default="UNMATCHED", index=True)
    match_detail: Mapped[str] = mapped_column(Text, default="")
    matched_exam_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), nullable=True
    )
    normalized_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN")


class ResultRevision(PkMixin, TsMixin):
    __tablename__ = "result_revisions"
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), index=True
    )
    normalized_status: Mapped[str] = mapped_column(String(24), index=True)
    source_row_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rta_result_rows.id"), nullable=True
    )
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("result_revisions.id"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(300), default="")


class ReassignmentExclusion(PkMixin, TsMixin):
    __tablename__ = "reassignment_exclusions"
    __table_args__ = (UniqueConstraint("student_id", "linguist_id", "scope"),)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id"), index=True
    )
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    source_exam_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), nullable=True
    )
    scope: Mapped[str] = mapped_column(String(40), default="SAME_LANGUAGE")
    policy_version: Mapped[str] = mapped_column(String(60), default="")
    state: Mapped[str] = mapped_column(String(24), default="ACTIVE", index=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FailureInvestigation(PkMixin, TsMixin):
    __tablename__ = "failure_investigations"
    __table_args__ = (UniqueConstraint("student_id", "streak_anchor_exam_id"),)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id"), index=True
    )
    streak_anchor_exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id")
    )
    state: Mapped[str] = mapped_column(String(24), default="OPEN", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    trigger_result_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("result_revisions.id"), nullable=True
    )
    streak_start_exam_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id"), nullable=True
    )
    resolution: Mapped[str] = mapped_column(Text, default="")
    history_flag: Mapped[str] = mapped_column(String(40), default="VERIFIED_STREAK")


class InvestigationAttempt(PkMixin):
    __tablename__ = "investigation_attempts"
    __table_args__ = (UniqueConstraint("case_id", "exam_id"),)
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("failure_investigations.id"), index=True
    )
    exam_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("examinations.id")
    )
    recording_status: Mapped[str] = mapped_column(String(30), default="UNKNOWN")
    review_status: Mapped[str] = mapped_column(String(30), default="PENDING")


class InvestigationEvidence(PkMixin, TsMixin):
    __tablename__ = "investigation_evidence"
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("failure_investigations.id"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(40), default="NOTE")
    source_id: Mapped[str] = mapped_column(String(80), default="")
    observation: Mapped[str] = mapped_column(Text, default="")
    certainty: Mapped[str] = mapped_column(String(24), default="OBSERVED")
    reviewer_state: Mapped[str] = mapped_column(String(24), default="PROVISIONAL")

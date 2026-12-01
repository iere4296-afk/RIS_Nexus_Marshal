from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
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


class LinguistContract(PkMixin, TsMixin):
    __tablename__ = "linguist_contracts"
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String(24), default="DRAFT", index=True)
    scope: Mapped[str] = mapped_column(String(60), default="EXAM_INTERPRETATION")
    notes: Mapped[str] = mapped_column(Text, default="")


class ContractFeeRule(PkMixin):
    __tablename__ = "contract_fee_rules"
    __table_args__ = (
        UniqueConstraint("contract_id", "service_state", "role", name="uq_fee_rule_key"),
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguist_contracts.id"), index=True
    )
    service_state: Mapped[str] = mapped_column(String(30), default="COMPLETED")
    role: Mapped[str] = mapped_column(String(20), default="PRIMARY")
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    amount_type: Mapped[str] = mapped_column(String(20), default="FIXED")  # FIXED / PERCENT
    rounding_policy: Mapped[str] = mapped_column(String(30), default="ROUND_2_HALF_UP")
    description: Mapped[str] = mapped_column(String(300), default="")


class AccrualEntry(PkMixin, TsMixin):
    __tablename__ = "accrual_entries"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        CheckConstraint("amount >= 0", name="ck_accrual_nonneg"),
    )
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assignments.id"), nullable=True, index=True
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguist_contracts.id")
    )
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contract_fee_rules.id"), nullable=True
    )
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    earnings_month: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    entry_kind: Mapped[str] = mapped_column(String(20), default="ACCRUAL")
    calculation: Mapped[dict] = jsonb(default=dict, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class MonthlyObligation(PkMixin, TsMixin):
    __tablename__ = "monthly_obligations"
    __table_args__ = (UniqueConstraint("linguist_id", "earnings_month", "currency"),)
    linguist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("linguists.id"), index=True
    )
    earnings_month: Mapped[str] = mapped_column(String(7), index=True)
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    original_cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_cycles.id"), nullable=True
    )
    earliest_cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_cycles.id"), nullable=True
    )
    original_cycle: Mapped[str] = mapped_column(String(7))  # e.g. 2027-03
    earliest_cycle: Mapped[str] = mapped_column(String(7))
    status: Mapped[str] = mapped_column(String(30), default="PENDING_INVOICE", index=True)
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    aed_equivalent: Mapped[float] = mapped_column(Numeric(18, 4), default=0)


class MonthlyObligationEntry(PkMixin):
    __tablename__ = "monthly_obligation_entries"
    __table_args__ = (UniqueConstraint("obligation_id", "accrual_entry_id"),)
    obligation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations.id"), index=True
    )
    accrual_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accrual_entries.id")
    )


class InvoiceRecord(PkMixin, TsMixin):
    __tablename__ = "monthly_obligations_invoices"
    __table_args__ = (UniqueConstraint("obligation_id"),)
    obligation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations.id"), index=True
    )
    submission_state: Mapped[str] = mapped_column(String(24), default="NOT_RECEIVED", index=True)
    validation_state: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    first_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    valid_submission_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    on_time: Mapped[bool | None] = mapped_column(nullable=True)


class InvoiceRevision(PkMixin, TsMixin):
    __tablename__ = "invoice_revisions"
    __table_args__ = (
        UniqueConstraint("invoice_id", "revision_no"),
        UniqueConstraint("document_hash"),
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations_invoices.id"), index=True
    )
    revision_no: Mapped[int] = mapped_column(Integer, default=1)
    document_hash: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(30), default="PORTAL_UPLOAD")
    file_name: Mapped[str] = mapped_column(String(300), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    supplier_ref: Mapped[str] = mapped_column(String(120), default="")
    invoice_number: Mapped[str] = mapped_column(String(120), default="")
    extraction: Mapped[dict] = jsonb(default=dict, nullable=False)


class InvoiceReview(PkMixin):
    __tablename__ = "invoice_reviews"
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations_invoices.id"), index=True
    )
    revision_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoice_revisions.id"), nullable=True
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(30), default="APPROVED")
    reason: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PaymentCycle(PkMixin, TsMixin):
    __tablename__ = "payment_cycles"
    payout_month: Mapped[str] = mapped_column(String(7), unique=True)  # 2027-03
    cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transfer_date: Mapped[str] = mapped_column(String(10), default="")
    close_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String(24), default="OPEN", index=True)


class PaymentDeferral(PkMixin, TsMixin):
    __tablename__ = "payment_deferrals"
    __table_args__ = (
        UniqueConstraint("obligation_id", "evaluated_cycle", "reason", name="uq_deferral_key"),
    )
    obligation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations.id"), index=True
    )
    evaluated_cycle: Mapped[str] = mapped_column(String(7))
    next_cycle: Mapped[str] = mapped_column(String(7))
    # MISSING_INVOICE / LATE_INVOICE / NOT_APPROVED / NOT_TRANSFERRED / PARTIAL_RESIDUAL
    reason: Mapped[str] = mapped_column(String(60))
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    policy_version: Mapped[str] = mapped_column(String(60), default="")
    detail: Mapped[str] = mapped_column(Text, default="")


class PaymentBatch(PkMixin, TsMixin):
    __tablename__ = "payment_batches"
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_cycles.id"), index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    state: Mapped[str] = mapped_column(String(24), default="DRAFT", index=True)
    snapshot_hash: Mapped[str] = mapped_column(String(64), default="")
    snapshot: Mapped[dict] = jsonb(default=dict, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(60), default="")
    export_reference: Mapped[str] = mapped_column(String(120), default="")


class PaymentAllocation(PkMixin, TsMixin):
    __tablename__ = "payment_allocations"
    __table_args__ = (UniqueConstraint("batch_id", "obligation_id"),)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_batches.id"), index=True
    )
    obligation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("monthly_obligations.id"), index=True
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    state: Mapped[str] = mapped_column(String(24), default="PROPOSED", index=True)


class Settlement(PkMixin, TsMixin):
    __tablename__ = "settlements"
    __table_args__ = (UniqueConstraint("allocation_id", "transfer_reference"),)
    allocation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_allocations.id"), index=True
    )
    transfer_reference: Mapped[str] = mapped_column(String(120), index=True)
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    amount: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    fees: Mapped[float] = mapped_column(Numeric(18, 4), default=0)
    settled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    evidence_ref: Mapped[str] = mapped_column(String(200), default="")


class FxQuote(PkMixin):
    __tablename__ = "fx_quotes"
    __table_args__ = (UniqueConstraint("base_currency", "quote_currency", "source", "observed_at"),)
    base_currency: Mapped[str] = mapped_column(String(3))
    quote_currency: Mapped[str] = mapped_column(String(3))
    rate: Mapped[float] = mapped_column(Numeric(18, 8))
    source: Mapped[str] = mapped_column(String(60), default="manual")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

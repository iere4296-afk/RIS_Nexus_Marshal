"""Monthly invoice compliance (M22) — blueprint §8.3."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.finance import (
    InvoiceRecord,
    InvoiceReview,
    InvoiceRevision,
    MonthlyObligation,
)
from app.services.finance import current_cycle, cycle_order, deadline_dt, defer
from app.services.timeutil import dubai_local


def get_or_create_invoice(db: Session, obligation_id: uuid.UUID) -> InvoiceRecord:
    inv = db.execute(
        select(InvoiceRecord).where(InvoiceRecord.obligation_id == obligation_id)
    ).scalar_one_or_none()
    if inv is None:
        inv = InvoiceRecord(obligation_id=obligation_id, submission_state="NOT_RECEIVED")
        db.add(inv)
        db.flush()
    return inv


def submit_invoice(
    db: Session,
    obligation: MonthlyObligation,
    *,
    channel: str,
    file_name: str,
    content_hash: str,
    amount: Decimal,
    currency: str,
    invoice_number: str = "",
    supplier_ref: str = "",
    received_at: datetime | None = None,
    extraction: dict | None = None,
    actor_request=None,
) -> InvoiceRecord:
    """Link any channel (portal upload, Outlook attachment, generated invoice) to one
    logical invoice obligation; duplicate hashes are flagged for review, not re-posted."""
    received_at = received_at or datetime.now(UTC)
    inv = get_or_create_invoice(db, obligation.id)

    dup = db.execute(
        select(InvoiceRevision).where(InvoiceRevision.document_hash == content_hash)
    ).scalar_one_or_none()
    if dup and dup.invoice_id == inv.id:
        return inv

    rev_no = db.execute(
        select(InvoiceRevision.revision_no)
        .where(InvoiceRevision.invoice_id == inv.id)
        .order_by(InvoiceRevision.revision_no.desc())
    ).scalars().first()
    rev = InvoiceRevision(
        invoice_id=inv.id,
        revision_no=(rev_no or 0) + 1,
        document_hash=content_hash,
        channel=channel,
        file_name=file_name,
        received_at=received_at,
        provider_received_at=received_at,
        amount=amount,
        currency=currency,
        invoice_number=invoice_number,
        supplier_ref=supplier_ref,
        extraction=extraction or {},
    )
    db.add(rev)
    if inv.first_received_at is None:
        inv.first_received_at = received_at
    deadline = deadline_dt(obligation.earnings_month)
    inv.on_time = received_at <= deadline
    inv.submission_state = "RECEIVED_ON_TIME" if inv.on_time else "RECEIVED_LATE"
    inv.validation_state = "PENDING"
    if inv.valid_submission_at is None:
        inv.valid_submission_at = received_at
    db.flush()

    if inv.on_time is False:
        # Late invoice defers only its own earnings month (§8.2): earliest eligible
        # cycle is at least next(original cycle) (§8.4 rule 3), evaluated at the
        # original cycle it missed.
        defer(db, obligation, obligation.original_cycle, "LATE_INVOICE",
              detail=f"received {dubai_local(received_at).isoformat()} after deadline "
                     f"{dubai_local(deadline).isoformat()}",
              actor_request=actor_request)
    audit(db, actor_request, "invoice.submitted", "invoice_record", inv.id,
          {"channel": channel, "on_time": inv.on_time, "amount": str(amount)})
    return inv


def review_invoice(
    db: Session,
    invoice_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    decision: str,
    reason: str = "",
    actor_request=None,
) -> InvoiceRecord:
    inv = db.get(InvoiceRecord, invoice_id)
    if inv is None:
        raise ValueError("invoice not found")
    oblig = db.get(MonthlyObligation, inv.obligation_id)
    db.add(InvoiceReview(
        invoice_id=inv.id,
        reviewer_id=reviewer_id,
        decision=decision,
        reason=reason,
    ))
    if decision == "APPROVED":
        inv.validation_state = "APPROVED"
        inv.approved_at = datetime.now(UTC)
        oblig.status = "ELIGIBLE"
    elif decision == "REJECTED":
        inv.validation_state = "REJECTED"
        oblig.status = "PENDING_INVOICE"
        latest = current_cycle()
        defer(db, oblig, max(latest, oblig.original_cycle, key=cycle_order),
              "NOT_APPROVED", detail=f"rejected: {reason}", actor_request=actor_request)
    elif decision == "CORRECTION_REQUIRED":
        inv.validation_state = "CORRECTION_REQUIRED"
    db.flush()
    audit(db, actor_request, "invoice.reviewed", "invoice_record", inv.id,
          {"decision": decision, "reason": reason})
    return inv

"""Cycle eligibility algorithm (M23) and payment batches (M24) - blueprint 8.4-8.6."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.finance import (
    InvoiceRecord,
    MonthlyObligation,
    PaymentAllocation,
    PaymentBatch,
    PaymentCycle,
    Settlement,
)
from app.services.finance import cycle_order, defer, ensure_cycle


def settle_amount(db: Session, obligation: MonthlyObligation) -> Decimal:
    settled = db.execute(
        select(PaymentAllocation).where(PaymentAllocation.obligation_id == obligation.id)
    ).scalars().all()
    return sum(
        (Decimal(str(a.amount)) for a in settled if a.state in ("APPROVED", "SETTLED")),
        Decimal("0"),
    )


def remaining_approved_balance(db: Session, obligation: MonthlyObligation) -> Decimal:
    inv = db.execute(
        select(InvoiceRecord).where(InvoiceRecord.obligation_id == obligation.id)
    ).scalar_one_or_none()
    if inv is None or inv.validation_state != "APPROVED":
        return Decimal("0")
    return max(Decimal(str(obligation.amount)) - settle_amount(db, obligation), Decimal("0"))


def invoice_is_approved(db: Session, obligation: MonthlyObligation) -> bool:
    inv = db.execute(
        select(InvoiceRecord).where(InvoiceRecord.obligation_id == obligation.id)
    ).scalar_one_or_none()
    return inv is not None and inv.validation_state == "APPROVED" and inv.approved_at is not None


def run_cycle(db: Session, cycle: str, policy_version: str = "finance-policy-v1",
              actor_request=None) -> dict:
    """§8.4 algorithm executed at a cycle cut-off. Idempotent via unique deferral keys."""
    ensure_cycle(db, cycle)
    order = cycle_order(cycle)
    preview = []
    for oblig in db.execute(select(MonthlyObligation)).scalars().all():
        if settle_amount(db, oblig) >= Decimal(str(oblig.amount)):
            continue  # fully settled; paid obligations never re-enter a batch (§8.2)
        if cycle_order(oblig.earliest_cycle) > order:
            continue  # not yet eligible
        blocking_hold = False  # no blocking hold implemented in MVP
        if blocking_hold:
            continue
        if not invoice_is_approved(db, oblig):
            inv = db.execute(
                select(InvoiceRecord).where(InvoiceRecord.obligation_id == oblig.id)
            ).scalar_one_or_none()
            if inv is None or inv.submission_state == "NOT_RECEIVED":
                defer(db, oblig, cycle, "MISSING_INVOICE", policy_version, actor_request=actor_request)
            elif inv.validation_state in ("PENDING", "CORRECTION_REQUIRED", "REJECTED"):
                defer(db, oblig, cycle, "NOT_APPROVED", policy_version, actor_request=actor_request)
            continue
        balance = remaining_approved_balance(db, oblig)
        if balance > 0:
            preview.append(
                {
                    "obligation_id": str(oblig.id),
                    "linguist_id": str(oblig.linguist_id),
                    "earnings_month": oblig.earnings_month,
                    "currency": oblig.currency,
                    "amount": str(balance),
                    "original_cycle": oblig.original_cycle,
                    "earliest_cycle": oblig.earliest_cycle,
                }
            )
    return {"cycle": cycle, "policy_version": policy_version, "eligible": preview,
            "generated_at": datetime.utcnow().isoformat()}


def create_batch(
    db: Session,
    cycle: str,
    created_by: uuid.UUID,
    actor_request=None,
    policy_version: str = "finance-policy-v1",
) -> PaymentBatch:
    result = run_cycle(db, cycle, policy_version)
    payload = json.dumps(result["eligible"], sort_keys=True)
    batch = PaymentBatch(
        cycle_id=ensure_cycle(db, cycle).id,
        created_by=created_by,
        state="DRAFT",
        snapshot=result,
        snapshot_hash=hashlib.sha256(payload.encode()).hexdigest(),
        policy_version=policy_version,
    )
    db.add(batch)
    db.flush()
    for item in result["eligible"]:
        db.add(PaymentAllocation(
            batch_id=batch.id,
            obligation_id=uuid.UUID(item["obligation_id"]),
            currency=item["currency"],
            amount=Decimal(item["amount"]),
            state="PROPOSED",
        ))
    audit(db, actor_request, "finance.batch_created", "payment_batch", batch.id,
          {"cycle": cycle, "lines": len(result["eligible"])})
    return batch


def approve_batch(db: Session, batch_id: uuid.UUID, approver: uuid.UUID,
                  actor_request=None) -> PaymentBatch:
    batch = db.get(PaymentBatch, batch_id)
    if batch is None:
        raise ValueError("batch not found")
    if batch.created_by == approver:
        raise PermissionError("maker-checker violation: preparer cannot approve own batch")
    if batch.state not in ("DRAFT", "SUBMITTED"):
        raise ValueError(f"batch in state {batch.state} cannot be approved")
    batch.approved_by = approver
    batch.state = "APPROVED"
    for alloc in db.execute(
        select(PaymentAllocation).where(PaymentAllocation.batch_id == batch.id)
    ).scalars().all():
        alloc.state = "APPROVED"
    audit(db, actor_request, "finance.batch_approved", "payment_batch", batch.id, {})
    return batch


def export_batch(db: Session, batch_id: uuid.UUID, actor_request=None) -> str:
    batch = db.get(PaymentBatch, batch_id)
    if batch.state != "APPROVED":
        raise ValueError("only approved batches can be exported")
    reference = f"PAYEXP-{batch.id.hex[:12].upper()}"
    batch.state = "EXPORTED"
    batch.export_reference = reference
    for alloc in db.execute(
        select(PaymentAllocation).where(PaymentAllocation.batch_id == batch.id)
    ).scalars().all():
        alloc.state = "EXPORTED"
    audit(db, actor_request, "finance.batch_exported", "payment_batch", batch.id,
          {"reference": reference})
    return reference


def reconcile_transfer(
    db: Session,
    batch_id: uuid.UUID,
    allocation_id: uuid.UUID,
    transfer_reference: str,
    amount: Decimal,
    settled_at: datetime,
    currency: str = "AED",
    fees: Decimal = Decimal("0"),
    evidence_ref: str = "",
    actor_request=None,
) -> Settlement:
    """Actual bank evidence only; idempotent on scoped transfer reference."""
    alloc = db.get(PaymentAllocation, allocation_id)
    if alloc is None or str(alloc.batch_id) != str(batch_id):
        raise ValueError("allocation not in batch")
    existing = db.execute(
        select(Settlement).where(
            Settlement.allocation_id == allocation_id,
            Settlement.transfer_reference == transfer_reference,
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    if alloc.state not in ("APPROVED", "EXPORTED"):
        raise ValueError(f"allocation state {alloc.state} cannot be settled")
    total_settled = sum(
        (Decimal(str(s.amount)) for s in db.execute(
            select(Settlement).where(Settlement.allocation_id == allocation_id)
        ).scalars().all()),
        Decimal("0"),
    )
    approved_amount = Decimal(str(alloc.amount))
    if total_settled + amount > approved_amount:
        raise ValueError(
            f"settlement exceeds approved allocation ({total_settled + amount} > {approved_amount})"
        )
    s = Settlement(
        allocation_id=allocation_id,
        transfer_reference=transfer_reference,
        currency=currency,
        amount=amount,
        fees=fees,
        settled_at=settled_at,
        evidence_ref=evidence_ref,
    )
    db.add(s)
    alloc.state = "SETTLED"
    db.flush()
    # Partial transfer leaves residual; defer it to the next cycle with non-transfer reason.
    oblig = db.get(MonthlyObligation, alloc.obligation_id)
    residual = approved_amount - total_settled - amount
    if residual > 0:
        cycle = db.get(PaymentCycle, db.get(PaymentBatch, batch_id).cycle_id)
        defer(db, oblig, cycle.payout_month, "PARTIAL_RESIDUAL",
              detail=f"residual {residual} {currency}", actor_request=actor_request)
        alloc.state = "PARTIALLY_PAID"
    audit(db, actor_request, "finance.settlement_recorded", "settlement", s.id,
          {"reference": transfer_reference, "amount": str(amount), "currency": currency})
    return s


def close_cycle(db: Session, cycle: str, actor_request=None) -> dict:
    """§8.4 step 8: anything approved-but-not-transferred carries to next cycle."""
    result = run_cycle(db, cycle, actor_request=actor_request)
    carried = 0
    for line in result["eligible"]:
        oblig = db.get(MonthlyObligation, uuid.UUID(line["obligation_id"]))
        defer(db, oblig, cycle, "NOT_TRANSFERRED", detail="cycle closed before transfer",
              actor_request=actor_request)
        carried += 1
    pc = ensure_cycle(db, cycle)
    pc.state = "CLOSED"
    audit(db, actor_request, "finance.cycle_closed", "payment_cycle", pc.id,
          {"carried": carried})
    return {"cycle": cycle, "carried": carried}

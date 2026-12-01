from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_roles, require_scope
from app.models.finance import (
    AccrualEntry,
    InvoiceRecord,
    LinguistContract,
    MonthlyObligation,
    PaymentCycle,
    PaymentDeferral,
)
from app.models.registry import Linguist
from app.services.finance import consolidate_obligation, post_accrual
from app.services.finance_cycle import (
    approve_batch,
    create_batch,
    export_batch,
    reconcile_transfer,
    run_cycle,
)
from app.services.invoices import review_invoice, submit_invoice

router = APIRouter(prefix="/finance", tags=["finance"])


@router.get("/contracts")
def contracts(db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    rows = db.execute(select(LinguistContract)).scalars().all()
    ling_map = {lg.id: lg for lg in db.execute(select(Linguist)).scalars().all()}
    return [
        {"id": str(c.id), "linguist": ling_map[c.linguist_id].code if c.linguist_id in ling_map else "?",
         "version": c.version, "currency": c.currency, "state": c.state,
         "effective_from": c.effective_from, "effective_to": c.effective_to}
        for c in rows
    ]


class PublishContractBody(BaseModel):
    approve_as: str = "FINANCE"


@router.post("/contracts/{contract_id}/publish")
def publish_contract(contract_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                     user=Depends(require_scope("finance"))):
    c = db.get(LinguistContract, contract_id)
    if c is None:
        raise HTTPException(404, "contract not found")
    c.state = "PUBLISHED"
    db.commit()
    return {"id": str(c.id), "state": c.state}


@router.get("/earnings")
def earnings(db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    rows = db.execute(
        select(AccrualEntry).order_by(AccrualEntry.earnings_month.desc()).limit(300)
    ).scalars().all()
    return [
        {"id": str(e.id), "linguist_id": str(e.linguist_id),
         "earnings_month": e.earnings_month, "amount": str(e.amount),
         "currency": e.currency, "entry_kind": e.entry_kind,
         "calculation": e.calculation, "idempotency_key": e.idempotency_key}
        for e in rows
    ]


class AccrueBody(BaseModel):
    contract_id: uuid.UUID
    assignment_id: uuid.UUID | None = None
    amount: Decimal
    amount_type: str = "FIXED"
    base_amount: Decimal = Decimal("0")
    earnings_month: str


@router.post("/earnings/accrue")
def accrue(body: AccrueBody, request: Request, db: Session = Depends(get_db),
           user=Depends(require_scope("finance"))):
    contract = db.get(LinguistContract, body.contract_id)
    if contract is None or contract.state != "PUBLISHED":
        raise HTTPException(422, "contract missing or not published")
    entry = post_accrual(
        db,
        assignment_id=body.assignment_id,
        contract=contract,
        rule_amount=body.amount,
        amount_type=body.amount_type,
        base_amount=body.base_amount,
        service_month=body.earnings_month,
        actor_request=request,
    )
    consolidate_obligation(db, contract.linguist_id, body.earnings_month, actor_request=request)
    db.commit()
    return {"accrual_id": str(entry.id), "amount": str(entry.amount), "currency": entry.currency}


class AdjustBody(BaseModel):
    amount: Decimal
    reason: str


@router.post("/earnings/{accrual_id}/adjust")
def adjust(accrual_id: uuid.UUID, body: AdjustBody, request: Request,
           db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    """Auditable debit/credit adjustment — never rewrites paid history (§8.2)."""
    entry = db.get(AccrualEntry, accrual_id)
    if entry is None:
        raise HTTPException(404, "accrual not found")
    adj = post_accrual(
        db,
        assignment_id=entry.assignment_id,
        contract=db.get(LinguistContract, entry.contract_id),
        rule_amount=body.amount,
        amount_type="FIXED",
        base_amount=Decimal("0"),
        service_month=entry.earnings_month,
        entry_kind="ADJUSTMENT",
        idempotency_key=f"adjust:{entry.id}:{body.reason}:{datetime.now(UTC).timestamp()}",
        actor_request=request,
    )
    consolidate_obligation(db, entry.linguist_id, entry.earnings_month, actor_request=request)
    db.commit()
    return {"adjustment_id": str(adj.id), "amount": str(adj.amount)}


@router.get("/invoices")
def invoices(db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    rows = db.execute(select(InvoiceRecord).order_by(InvoiceRecord.created_at.desc()).limit(200)).scalars().all()
    oblig_map = {o.id: o for o in db.execute(select(MonthlyObligation)).scalars().all()}
    ling_map = {lg.id: lg for lg in db.execute(select(Linguist)).scalars().all()}
    return [
        {
            "id": str(i.id),
            "linguist": ling_map[oblig_map[i.obligation_id].linguist_id].code
                if i.obligation_id in oblig_map and oblig_map[i.obligation_id].linguist_id in ling_map else "?",
            "earnings_month": oblig_map[i.obligation_id].earnings_month if i.obligation_id in oblig_map else "?",
            "submission_state": i.submission_state,
            "validation_state": i.validation_state,
            "on_time": i.on_time,
            "first_received_at": i.first_received_at,
            "approved_at": i.approved_at,
        }
        for i in rows
    ]


class InvoiceSubmitBody(BaseModel):
    obligation_id: uuid.UUID
    channel: str = "PORTAL_UPLOAD"
    file_name: str = "invoice.pdf"
    content: str
    amount: Decimal
    currency: str = "AED"
    invoice_number: str = ""
    supplier_ref: str = ""
    received_at: datetime | None = None


@router.post("/invoices/submit")
def invoice_submit(body: InvoiceSubmitBody, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_scope("finance"))):
    import hashlib
    oblig = db.get(MonthlyObligation, body.obligation_id)
    if oblig is None:
        raise HTTPException(404, "obligation not found")
    inv = submit_invoice(
        db, oblig, channel=body.channel, file_name=body.file_name,
        content_hash=hashlib.sha256(body.content.encode()).hexdigest(),
        amount=body.amount, currency=body.currency, invoice_number=body.invoice_number,
        supplier_ref=body.supplier_ref, received_at=body.received_at, actor_request=request,
    )
    db.commit()
    return {"invoice_id": str(inv.id), "submission_state": inv.submission_state,
            "on_time": inv.on_time, "validation_state": inv.validation_state}


class ReviewBody(BaseModel):
    decision: str
    reason: str = ""


@router.post("/invoices/{invoice_id}/review")
def invoice_review(invoice_id: uuid.UUID, body: ReviewBody, request: Request,
                   db: Session = Depends(get_db), user=Depends(require_roles("FINANCE", "ADMIN"))):
    if body.decision not in ("APPROVED", "REJECTED", "CORRECTION_REQUIRED"):
        raise HTTPException(422, "invalid decision")
    try:
        inv = review_invoice(db, invoice_id, request.state.user.id, body.decision,
                             body.reason, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"invoice_id": str(inv.id), "validation_state": inv.validation_state}


@router.get("/cycles")
def cycles(db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    rows = db.execute(select(PaymentCycle).order_by(PaymentCycle.payout_month)).scalars().all()
    return [{"payout_month": c.payout_month, "state": c.state, "cutoff_at": c.cutoff_at,
             "transfer_date": c.transfer_date, "close_at": c.close_at} for c in rows]


@router.get("/cycles/{cycle}/preview")
def cycle_preview(cycle: str, db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    return run_cycle(db, cycle)


class BatchCreate(BaseModel):
    cycle: str


@router.post("/cycles/{cycle}/batches", status_code=201)
def create_batch_route(cycle: str, request: Request, db: Session = Depends(get_db),
                       user=Depends(require_scope("finance"))):
    try:
        batch = create_batch(db, cycle, request.state.user.id, actor_request=request)
    except Exception as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"batch_id": str(batch.id), "state": batch.state, "cycle": cycle,
            "snapshot": batch.snapshot}


@router.post("/batches/{batch_id}/approve")
def approve(batch_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
            user=Depends(require_roles("FINANCE", "ADMIN"))):
    try:
        batch = approve_batch(db, batch_id, request.state.user.id, actor_request=request)
    except (ValueError, PermissionError) as exc:
        db.rollback()
        status_code = 403 if isinstance(exc, PermissionError) else 422
        raise HTTPException(status_code, str(exc)) from None
    db.commit()
    return {"batch_id": str(batch.id), "state": batch.state}


@router.post("/batches/{batch_id}/export")
def export(batch_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
           user=Depends(require_scope("finance"))):
    try:
        ref = export_batch(db, batch_id, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"batch_id": str(batch_id), "export_reference": ref}


class ReconcileBody(BaseModel):
    allocation_id: uuid.UUID
    transfer_reference: str
    amount: Decimal
    settled_at: datetime | None = None
    fees: Decimal = Decimal("0")
    evidence_ref: str = ""


@router.post("/batches/{batch_id}/reconcile")
def reconcile(batch_id: uuid.UUID, body: ReconcileBody, request: Request,
              db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    try:
        s = reconcile_transfer(
            db, batch_id, body.allocation_id, body.transfer_reference, body.amount,
            body.settled_at or datetime.now(UTC),
            fees=body.fees, evidence_ref=body.evidence_ref, actor_request=request,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"settlement_id": str(s.id), "amount": str(s.amount), "currency": s.currency}


@router.post("/cycles/{cycle}/close")
def close(cycle: str, request: Request, db: Session = Depends(get_db),
          user=Depends(require_scope("finance"))):
    from app.services.finance_cycle import close_cycle
    outcome = close_cycle(db, cycle, actor_request=request)
    db.commit()
    return outcome


@router.get("/deferrals")
def deferrals(db: Session = Depends(get_db), user=Depends(require_scope("finance"))):
    rows = db.execute(
        select(PaymentDeferral).order_by(PaymentDeferral.created_at.desc()).limit(200)
    ).scalars().all()
    oblig_map = {o.id: o for o in db.execute(select(MonthlyObligation)).scalars().all()}
    return [
        {"id": str(d.id),
         "earnings_month": oblig_map[d.obligation_id].earnings_month if d.obligation_id in oblig_map else "?",
         "evaluated_cycle": d.evaluated_cycle, "next_cycle": d.next_cycle,
         "reason": d.reason, "amount": str(d.amount), "detail": d.detail}
        for d in rows
    ]

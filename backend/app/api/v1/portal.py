from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models.finance import (
    InvoiceRecord,
    MonthlyObligation,
    PaymentAllocation,
    PaymentDeferral,
    Settlement,
)
from app.models.iam import User
from app.models.ops import Assignment, Examination
from app.services.invoices import submit_invoice
from app.services.timeutil import dubai_local

router = APIRouter(prefix="/portal", tags=["portal"])


def _current_linguist(db: Session, user: User):
    if user.linguist_id is None:
        raise HTTPException(403, "user is not linked to a linguist profile")
    return user.linguist_id


@router.get("/assignments")
def my_assignments(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    lid = _current_linguist(db, user)
    rows = db.execute(
        select(Assignment).where(Assignment.linguist_id == lid)
        .order_by(Assignment.created_at.desc()).limit(100)
    ).scalars().all()
    out = []
    for a in rows:
        exam = db.get(Examination, a.exam_id)
        from app.models.registry import Centre
        centre = db.get(Centre, exam.centre_id)
        out.append({
            "assignment_id": str(a.id),
            "exam_ref": exam.exam_ref,
            "start_dubai": dubai_local(exam.start_utc).isoformat(),
            "centre": centre.code if centre else "?",
            "role": a.role,
            "state": a.state,
            "operational_state": exam.operational_state,
        })
    return out


@router.get("/earnings")
def my_earnings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    lid = _current_linguist(db, user)
    obligs = db.execute(
        select(MonthlyObligation).where(MonthlyObligation.linguist_id == lid)
        .order_by(MonthlyObligation.earnings_month.desc())
    ).scalars().all()
    out = []
    for o in obligs:
        inv = db.execute(
            select(InvoiceRecord).where(InvoiceRecord.obligation_id == o.id)
        ).scalar_one_or_none()
        deferrals = db.execute(
            select(PaymentDeferral).where(PaymentDeferral.obligation_id == o.id)
            .order_by(PaymentDeferral.created_at)
        ).scalars().all()
        out.append({
            "earnings_month": o.earnings_month,
            "amount": str(o.amount),
            "currency": o.currency,
            "status": o.status,
            "original_cycle": o.original_cycle,
            "earliest_cycle": o.earliest_cycle,
            "invoice": {"submission_state": inv.submission_state if inv else "NOT_RECEIVED",
                        "validation_state": inv.validation_state if inv else "PENDING"}
            if inv else None,
            "deferrals": [{"evaluated_cycle": d.evaluated_cycle, "next_cycle": d.next_cycle,
                           "reason": d.reason} for d in deferrals],
        })
    return out


class PortalInvoiceBody(BaseModel):
    earnings_month: str
    file_name: str = "invoice.pdf"
    content: str
    amount: float | None = None


@router.post("/invoices")
def upload_invoice(body: PortalInvoiceBody, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    import hashlib
    lid = _current_linguist(db, user)
    oblig = db.execute(
        select(MonthlyObligation).where(
            MonthlyObligation.linguist_id == lid,
            MonthlyObligation.earnings_month == body.earnings_month,
        )
    ).scalar_one_or_none()
    if oblig is None:
        raise HTTPException(404, f"no obligation for {body.earnings_month}")
    from decimal import Decimal
    inv = submit_invoice(
        db, oblig, channel="PORTAL_UPLOAD", file_name=body.file_name,
        content_hash=hashlib.sha256(body.content.encode()).hexdigest(),
        amount=Decimal(str(body.amount)) if body.amount else Decimal(str(oblig.amount)),
        currency=oblig.currency,
        received_at=None,
        actor_request=request,
    )
    db.commit()
    return {"invoice_id": str(inv.id), "submission_state": inv.submission_state,
            "on_time": inv.on_time,
            "note": "Validation and approval are performed by finance; approval is not automatic."}


@router.post("/invoices/{invoice_id}/confirm-generated")
def confirm_generated(invoice_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Linguist confirms a system-generated invoice (no fabricated acceptance)."""
    lid = _current_linguist(db, user)
    inv = db.get(InvoiceRecord, invoice_id)
    if inv is None:
        raise HTTPException(404, "invoice not found")
    oblig = db.get(MonthlyObligation, inv.obligation_id)
    if oblig.linguist_id != lid:
        raise HTTPException(403, "not your invoice")
    from decimal import Decimal
    inv2 = submit_invoice(
        db, oblig, channel="GENERATED_CONFIRMED",
        file_name=f"generated-{oblig.earnings_month}.pdf",
        content_hash=f"generated:{oblig.id}:{oblig.amount}",
        amount=Decimal(str(oblig.amount)), currency=oblig.currency,
        actor_request=request,
    )
    db.commit()
    return {"invoice_id": str(inv2.id), "submission_state": inv2.submission_state}


@router.get("/payments")
def my_payments(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    lid = _current_linguist(db, user)
    obligs = db.execute(
        select(MonthlyObligation).where(MonthlyObligation.linguist_id == lid)
    ).scalars().all()
    out = []
    for o in obligs:
        allocs = db.execute(
            select(PaymentAllocation).where(PaymentAllocation.obligation_id == o.id)
        ).scalars().all()
        for a in allocs:
            settled = db.execute(
                select(Settlement).where(Settlement.allocation_id == a.id)
            ).scalars().all()
            out.append({
                "earnings_month": o.earnings_month,
                "currency": a.currency,
                "allocated_amount": str(a.amount),
                "allocation_state": a.state,
                "settled": [{"amount": str(s.amount), "settled_at": s.settled_at,
                             "reference_masked": s.transfer_reference[:4] + "***"}
                            for s in settled],
            })
    return out

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import require_scope
from app.models.ops import BookingCandidate, BookingMessage
from app.services.booking_intake import approve_candidate

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.get("/inbox")
def inbox(db: Session = Depends(get_db), user=Depends(require_scope("bookings"))):
    rows = db.execute(
        select(BookingCandidate).order_by(BookingCandidate.created_at.desc()).limit(200)
    ).scalars().all()
    out = []
    for c in rows:
        msg = db.get(BookingMessage, c.message_id)
        out.append({
            "id": str(c.id),
            "message_id": str(c.message_id),
            "sender": msg.sender if msg else "",
            "subject": msg.subject if msg else "",
            "received_at": msg.received_at if msg else None,
            "intent": c.intent,
            "extracted": c.extracted,
            "confidence": float(c.confidence),
            "validation_state": c.validation_state,
            "validation_issues": c.validation_issues.get("issues", []),
            "state": c.state,
            "duplicate_of_exam_id": str(c.duplicate_of_exam_id) if c.duplicate_of_exam_id else None,
        })
    return out


@router.get("/inbox/{candidate_id}")
def inbox_item(candidate_id: uuid.UUID, db: Session = Depends(get_db),
               user=Depends(require_scope("bookings"))):
    c = db.get(BookingCandidate, candidate_id)
    if c is None:
        raise HTTPException(404, "candidate not found")
    msg = db.get(BookingMessage, c.message_id)
    return {
        "id": str(c.id),
        "intent": c.intent,
        "extracted": c.extracted,
        "confidence": float(c.confidence),
        "validation_state": c.validation_state,
        "validation_issues": c.validation_issues.get("issues", []),
        "state": c.state,
        "message": {
            "sender": msg.sender,
            "subject": msg.subject,
            "body": msg.body_text,
            "received_at": msg.received_at,
        },
    }


@router.post("/inbox/{candidate_id}/approve")
def approve(candidate_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
            user=Depends(require_scope("bookings"))):
    try:
        exam = approve_candidate(db, candidate_id, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {
        "approved": True,
        "state": "DUPLICATE" if exam is None else "APPROVED",
        "exam": None if exam is None else {
            "id": str(exam.id), "exam_ref": exam.exam_ref,
            "start_utc": exam.start_utc, "operational_state": exam.operational_state,
        },
    }


@router.post("/inbox/{candidate_id}/reject")
def reject(candidate_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
           user=Depends(require_scope("bookings"))):
    c = db.get(BookingCandidate, candidate_id)
    if c is None:
        raise HTTPException(404, "candidate not found") from None
    c.state = "REJECTED"
    audit(db, request, "booking.rejected", "booking_candidate", c.id, {})
    db.commit()
    return {"state": "REJECTED"}

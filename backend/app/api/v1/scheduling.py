from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.ops import Assignment, Examination
from app.models.registry import Centre, ExamType, Language, Linguist, Student
from app.services.eligibility import evaluate_exam
from app.services.exam_service import reschedule as reschedule_exam
from app.services.exam_service import transition as transition_exam
from app.services.offers import create_assignment, create_offer
from app.services.reservations import reserve
from app.services.timeutil import dubai_local

router = APIRouter(tags=["scheduling"])


@router.get("/exams")
def list_exams(from_date: str | None = None, to_date: str | None = None,
               centre: str | None = None, state: str | None = None,
               db: Session = Depends(get_db), user=Depends(require_scope("exams"))):
    q = select(Examination).order_by(Examination.start_utc).limit(500)
    if from_date:
        q = q.where(Examination.start_utc >= datetime.fromisoformat(from_date))
    if to_date:
        q = q.where(Examination.start_utc <= datetime.fromisoformat(to_date))
    if state:
        q = q.where(Examination.operational_state == state)
    rows = db.execute(q).scalars().all()
    centre_map = {c.id: c for c in db.execute(select(Centre)).scalars().all()}
    lang_map = {lg.id: lg for lg in db.execute(select(Language)).scalars().all()}
    type_map = {t.id: t for t in db.execute(select(ExamType)).scalars().all()}
    st_map = {s.id: s for s in db.execute(select(Student)).scalars().all()}
    out = []
    for e in rows:
        if centre and str(centre_map.get(e.centre_id).code if centre_map.get(e.centre_id) else "") != centre:
            continue
        assignments = db.execute(
            select(Assignment).where(
                Assignment.exam_id == e.id, Assignment.state.in_(["OFFERED", "ACCEPTED"])
            )
        ).scalars().all()
        out.append({
            "id": str(e.id),
            "exam_ref": e.exam_ref,
            "student": {"id": str(e.student_id), "tfn": st_map[e.student_id].tfn,
                        "name": st_map[e.student_id].name},
            "centre": centre_map[e.centre_id].code,
            "language": lang_map[e.language_id].code,
            "exam_type": type_map[e.exam_type_id].code,
            "start_utc": e.start_utc,
            "start_dubai": dubai_local(e.start_utc).isoformat(),
            "end_utc": e.end_utc,
            "operational_state": e.operational_state,
            "official_outcome": e.official_outcome,
            "assignment": [{"linguist_id": str(a.linguist_id), "role": a.role, "state": a.state}
                           for a in assignments],
        })
    return out


@router.get("/schedule")
def schedule(day: str | None = None, db: Session = Depends(get_db),
             user=Depends(require_scope("exams"))):
    if not day:
        day = datetime.now(UTC).strftime("%Y-%m-%d")
    start = datetime.fromisoformat(day)
    rows = db.execute(
        select(Examination)
        .where(Examination.start_utc >= start,
               Examination.start_utc < start + timedelta(days=1))
        .order_by(Examination.start_utc)
    ).scalars().all()
    return [{"exam_ref": e.exam_ref, "start_utc": e.start_utc,
             "state": e.operational_state} for e in rows]


@router.get("/exams/{exam_id}/eligible-linguists")
def eligible(exam_id: uuid.UUID, db: Session = Depends(get_db),
             user=Depends(require_scope("schedule"))):
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise HTTPException(404, "exam not found")
    return evaluate_exam(db, exam)


class AssignBody(BaseModel):
    linguist_id: uuid.UUID
    role: str = "PRIMARY"
    reason: str = ""
    create_offer: bool = True


@router.post("/exams/{exam_id}/assign")
def assign(exam_id: uuid.UUID, body: AssignBody, request: Request,
           db: Session = Depends(get_db), user=Depends(require_scope("schedule"))):
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise HTTPException(404, "exam not found")
    ling = db.get(Linguist, body.linguist_id)
    if ling is None:
        raise HTTPException(404, "linguist not found")
    decision = evaluate_exam(db, exam)
    entry = next((c for c in decision["candidates"] if c["linguist_id"] == str(body.linguist_id)), None)
    if entry is None or not entry["eligible"]:
        raise HTTPException(422, {
            "error": "linguist not eligible",
            "failed_constraints": entry["failed_constraints"] if entry else ["NOT_EVALUATED"],
        })
    try:
        reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT",
                resource_id=ling.id, starts_at=exam.start_utc, ends_at=exam.end_utc)
        assignment = create_assignment(db, exam, ling.id, role=body.role,
                                       policy_version=decision["policy_version"],
                                       reason=body.reason, actor_request=request)
        offer = create_offer(db, assignment, actor_request=request) if body.create_offer else None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    db.commit()
    return {
        "assignment_id": str(assignment.id),
        "offer_id": str(offer.id) if offer else None,
        "rank": entry["rank"],
        "score": entry["score"],
        "ranking_components": entry["ranking_components"],
    }


class ReplaceBody(BaseModel):
    linguist_id: uuid.UUID | None = None
    reason: str = ""


@router.post("/assignments/{assignment_id}/replace")
def replace_assignment(assignment_id: uuid.UUID, body: ReplaceBody, request: Request,
                       db: Session = Depends(get_db), user=Depends(require_scope("schedule"))):
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise HTTPException(404, "assignment not found") from None
    if body.linguist_id is None:
        raise HTTPException(422, "replacement linguist_id required; system never auto-selects") from None
    exam = db.get(Examination, assignment.exam_id)
    try:
        reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT",
                resource_id=body.linguist_id, starts_at=exam.start_utc, ends_at=exam.end_utc)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    assignment.state = "REPLACED"
    new_assignment = create_assignment(db, exam, body.linguist_id, reason=f"replacement: {body.reason}",
                                       actor_request=request)
    offer = create_offer(db, new_assignment, actor_request=request)
    db.commit()
    return {"assignment_id": str(new_assignment.id), "offer_id": str(offer.id)}


class TransitionBody(BaseModel):
    to_state: str
    reason: str = ""


@router.post("/exams/{exam_id}/transition")
def exam_transition(exam_id: uuid.UUID, body: TransitionBody, request: Request,
                    db: Session = Depends(get_db), user=Depends(require_scope("exams"))):
    try:
        exam = transition_exam(db, exam_id, body.to_state, actor_request=request, reason=body.reason)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"exam_ref": exam.exam_ref, "operational_state": exam.operational_state}


class RescheduleBody(BaseModel):
    new_start_utc: datetime
    new_end_utc: datetime | None = None
    reason: str = ""


@router.post("/exams/{exam_id}/reschedule")
def exam_reschedule(exam_id: uuid.UUID, body: RescheduleBody, request: Request,
                    db: Session = Depends(get_db), user=Depends(require_scope("exams"))):
    try:
        exam = reschedule_exam(db, exam_id, body.new_start_utc, body.new_end_utc,
                               reason=body.reason, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"exam_ref": exam.exam_ref, "start_utc": exam.start_utc, "end_utc": exam.end_utc}

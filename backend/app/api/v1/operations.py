from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.ops import (
    Assignment,
    Examination,
    ReadinessCheck,
    TeamsSession,
)
from app.models.registry import Centre, Language, Linguist, Student
from app.services.exam_service import readiness as readiness_check
from app.services.integrations_gate import confirm_recording_for_exam, teams_adapter
from app.services.timeutil import dubai_local

router = APIRouter(tags=["operations"])


@router.get("/operations/today")
def operations_today(db: Session = Depends(get_db), user=Depends(require_scope("operations"))):
    now = datetime.now(UTC)
    start = (now - timedelta(hours=12)).replace(hour=0, minute=0, second=0, microsecond=0)
    exams = db.execute(
        select(Examination)
        .where(Examination.start_utc >= start - timedelta(hours=24),
               Examination.start_utc < start + timedelta(days=2))
        .order_by(Examination.start_utc)
    ).scalars().all()
    centre_map = {c.id: c for c in db.execute(select(Centre)).scalars().all()}
    ling_map = {lg.id: lg for lg in db.execute(select(Linguist)).scalars().all()}
    st_map = {s.id: s for s in db.execute(select(Student)).scalars().all()}
    out = []
    for e in exams:
        sessions = db.execute(
            select(TeamsSession).where(TeamsSession.exam_id == e.id)
        ).scalars().all()
        checks = db.execute(
            select(ReadinessCheck).where(ReadinessCheck.exam_id == e.id)
            .order_by(ReadinessCheck.checked_at.desc())
        ).scalars().all()
        assignments = db.execute(
            select(Assignment).where(Assignment.exam_id == e.id,
                                     Assignment.state.in_(["OFFERED", "ACCEPTED"]))
        ).scalars().all()
        out.append({
            "id": str(e.id),
            "exam_ref": e.exam_ref,
            "student_tfn": st_map[e.student_id].tfn,
            "centre": centre_map[e.centre_id].code,
            "language": db.get(Language, e.language_id).code,
            "start_dubai": dubai_local(e.start_utc).isoformat(),
            "operational_state": e.operational_state,
            "linguists": [{"name": ling_map[a.linguist_id].name, "role": a.role, "state": a.state}
                          for a in assignments if a.linguist_id in ling_map],
            "teams": [{"mode": s.mode, "observed_state": s.observed_state,
                       "recording_confirmed": s.recording_confirmed_at is not None}
                      for s in sessions],
            "readiness": [{"participant_type": c.participant_type, "source": c.source,
                           "state": c.state, "checked_at": c.checked_at}
                          for c in checks[:5]],
        })
    return {"generated_at": now.isoformat(), "exams": out}


class ReadinessBody(BaseModel):
    participant_type: str = "DEVICE"
    source: str = "MANUAL"
    state: str = "READY"
    detail: dict = {}


@router.post("/exams/{exam_id}/readiness")
def exam_readiness(exam_id: uuid.UUID, body: ReadinessBody, request: Request,
                   db: Session = Depends(get_db), user=Depends(require_scope("operations"))):
    try:
        outcome = readiness_check(db, exam_id, body.participant_type, body.source,
                                  body.state, body.detail, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"exam_id": str(exam_id), "readiness_outcome": outcome}


@router.get("/exams/{exam_id}/teams-launch")
def teams_launch(exam_id: uuid.UUID, db: Session = Depends(get_db),
                 user=Depends(require_scope("operations"))):
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise HTTPException(404, "exam not found") from None
    session = db.execute(
        select(TeamsSession).where(TeamsSession.exam_id == exam.id)
    ).scalars().first()
    if session is None or not session.meeting_ref:
        raise HTTPException(409, "no Teams session prepared for this exam; POST /exams/{id}/meeting first") from None
    return {
        "join_url": session.meeting_ref,
        "observed_state": session.observed_state,
        "mode": session.mode,
        "consent_note": "Staff-assisted direct call: a staff member joins first and confirms "
                        "connection and recording before the exam starts.",
    }


class MeetingBody(BaseModel):
    teams_account_id: uuid.UUID | None = None


@router.post("/exams/{exam_id}/meeting")
def prepare_meeting(exam_id: uuid.UUID, body: MeetingBody, request: Request,
                    db: Session = Depends(get_db), user=Depends(require_scope("operations"))):
    exam = db.get(Examination, exam_id)
    if exam is None:
        raise HTTPException(404, "exam not found") from None
    try:
        session = teams_adapter(db).prepare_session(db, exam, body.teams_account_id, request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    db.commit()
    return {"teams_session_id": str(session.id), "mode": session.mode,
            "observed_state": session.observed_state}


class ConfirmRecordingBody(BaseModel):
    teams_session_id: uuid.UUID


@router.post("/exams/{exam_id}/recording-confirmation")
def confirm_recording(exam_id: uuid.UUID, body: ConfirmRecordingBody, request: Request,
                      db: Session = Depends(get_db), user=Depends(require_scope("operations"))):
    try:
        link = confirm_recording_for_exam(db, exam_id, body.teams_session_id, request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"recording_id": str(link.recording_id), "match_state": link.match_state}

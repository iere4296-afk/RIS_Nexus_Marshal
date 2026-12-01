from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.ops import Examination
from app.models.quality import (
    ExamRecordingLink,
    QaAssessment,
    QaChecklist,
    QaChecklistItem,
    QaFinding,
    Recording,
    TranscriptionJob,
    TranscriptSegment,
)
from app.services.media_qa import (
    match_recording_to_exam,
    publish_checklist,
    run_mock_assessment,
    verify_assessment,
)

router = APIRouter(tags=["quality"])


@router.get("/recordings")
def list_recordings(db: Session = Depends(get_db), user=Depends(require_scope("recordings"))):
    rows = db.execute(select(Recording).order_by(Recording.detected_at.desc()).limit(200)).scalars().all()
    return [
        {"id": str(r.id), "drive_id": r.drive_id, "item_id": r.item_id, "name": r.name,
         "status": r.status, "match_state": r.match_state,
         "duration_seconds": r.duration_seconds, "detected_at": r.detected_at}
        for r in rows
    ]


class MatchBody(BaseModel):
    exam_id: uuid.UUID
    verified: bool = True


@router.post("/recordings/{recording_id}/match")
def match(recording_id: uuid.UUID, body: MatchBody, request: Request,
          db: Session = Depends(get_db), user=Depends(require_scope("recordings"))):
    exam = db.get(Examination, body.exam_id)
    if exam is None:
        raise HTTPException(404, "exam not found")
    link = match_recording_to_exam(
        db, recording_id, body.exam_id,
        match_method="MANUAL" if body.verified else "AUTO",
        verified_by=request.state.user.id if body.verified else None,
        actor_request=request,
    )
    db.commit()
    return {"link_id": str(link.id), "match_state": link.match_state}


class AnalyzeBody(BaseModel):
    checklist_id: uuid.UUID | None = None


@router.post("/recordings/{recording_id}/analyze")
def analyze(recording_id: uuid.UUID, body: AnalyzeBody, request: Request,
            db: Session = Depends(get_db), user=Depends(require_scope("qa"))):
    link = db.execute(
        select(ExamRecordingLink).where(ExamRecordingLink.recording_id == recording_id)
    ).scalars().first()
    if link is None:
        raise HTTPException(409, "recording not matched to an exam yet")
    checklist_id = body.checklist_id
    if checklist_id is None:
        cl = db.execute(
            select(QaChecklist).where(QaChecklist.status == "PUBLISHED")
            .order_by(QaChecklist.version.desc())
        ).scalars().first()
        if cl is None:
            cl = db.execute(
                select(QaChecklist).where(QaChecklist.code == "PROCEDURE")
                .order_by(QaChecklist.version.desc())
            ).scalars().first()
        checklist_id = cl.id if cl else None
    if checklist_id is None:
        raise HTTPException(409, "no QA checklist available; publish one first")
    assessment = run_mock_assessment(db, link.exam_id, checklist_id, recording_id,
                                     actor_request=request)
    db.commit()
    return {"assessment_id": str(assessment.id), "review_state": assessment.review_state,
            "provisional_score": float(assessment.provisional_score or 0)}


@router.get("/recordings/{recording_id}/playback")
def playback(recording_id: uuid.UUID, db: Session = Depends(get_db),
             user=Depends(require_scope("recordings"))):
    """No public URL / no media duplication: returns transcript segments for synchronized
    review playback; actual media stays in OneDrive behind restricted access."""
    rec = db.get(Recording, recording_id)
    if rec is None:
        raise HTTPException(404, "recording not found")
    job = db.execute(
        select(TranscriptionJob).where(TranscriptionJob.recording_id == rec.id)
        .order_by(TranscriptionJob.created_at.desc())
    ).scalars().first()
    segments = []
    if job:
        segs = db.execute(
            select(TranscriptSegment).where(TranscriptSegment.transcript_id == job.id)
            .order_by(TranscriptSegment.start_ms)
        ).scalars().all()
        segments = [
            {"speaker": s.speaker_label, "start_ms": s.start_ms, "end_ms": s.end_ms,
             "original": s.original_text, "translation": s.translation}
            for s in segs
        ]
    return {
        "recording_id": str(rec.id),
        "media_location": "OneDrive (restricted; no duplicated media)",
        "drive_id": rec.drive_id,
        "item_id": rec.item_id,
        "duration_seconds": rec.duration_seconds,
        "transcript": segments,
    }


@router.get("/qa/reviews")
def qa_queue(db: Session = Depends(get_db), user=Depends(require_scope("qa"))):
    rows = db.execute(
        select(QaAssessment).order_by(QaAssessment.created_at.desc()).limit(100)
    ).scalars().all()
    return [
        {"id": str(a.id), "exam_id": str(a.exam_id), "model": a.model,
         "review_state": a.review_state,
         "provisional_score": float(a.provisional_score) if a.provisional_score is not None else None,
         "certainty_labels": a.certainty_labels}
        for a in rows
    ]


@router.get("/qa/assessments/{assessment_id}")
def assessment_detail(assessment_id: uuid.UUID, db: Session = Depends(get_db),
                      user=Depends(require_scope("qa"))):
    a = db.get(QaAssessment, assessment_id)
    if a is None:
        raise HTTPException(404, "assessment not found")
    findings = db.execute(
        select(QaFinding).where(QaFinding.assessment_id == a.id)
    ).scalars().all()
    items = {str(i.id): i for i in db.execute(
        select(QaChecklistItem).where(QaChecklistItem.checklist_id == a.checklist_id)
    ).scalars().all()}
    return {
        "id": str(a.id),
        "review_state": a.review_state,
        "provisional_score": float(a.provisional_score) if a.provisional_score is not None else None,
        "certainty_labels": a.certainty_labels,
        "findings": [
            {"item": items[str(f.item_id)].code if str(f.item_id) in items else "?",
             "requirement": items[str(f.item_id)].requirement if str(f.item_id) in items else "",
             "status": f.status, "certainty": f.certainty,
             "start_ms": f.start_ms, "end_ms": f.end_ms, "note": f.note}
            for f in findings
        ],
    }


class VerifyBody(BaseModel):
    decision: str = "APPROVE"
    verified_score: float | None = None
    reason: str = ""


@router.post("/qa/assessments/{assessment_id}/verify")
def verify(assessment_id: uuid.UUID, body: VerifyBody, request: Request,
           db: Session = Depends(get_db), user=Depends(require_scope("qa"))):
    a = verify_assessment(db, assessment_id, request.state.user.id, body.decision,
                          body.verified_score, body.reason, actor_request=request)
    db.commit()
    return {"id": str(a.id), "review_state": a.review_state}


@router.post("/qa/checklists/{checklist_id}/publish")
def publish(checklist_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
            user=Depends(require_scope("qa"))):
    try:
        cl = publish_checklist(db, checklist_id, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(cl.id), "code": cl.code, "version": cl.version, "status": cl.status}

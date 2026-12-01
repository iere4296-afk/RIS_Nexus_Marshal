from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.quality import (
    FailureInvestigation,
    InvestigationAttempt,
    InvestigationEvidence,
    RtaImportBatch,
    RtaResultRow,
)
from app.services.investigations import (
    add_evidence,
    assign_case,
    resolve_case,
)
from app.services.results import commit_batch, stage_import

router = APIRouter(tags=["intelligence"])


class ImportBody(BaseModel):
    rows: list[dict]
    filename: str = "upload.csv"
    mode: str = "DRY_RUN"


@router.post("/results/import")
def results_import(body: ImportBody, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_scope("results"))):
    if body.mode not in ("DRY_RUN", "COMMIT"):
        raise HTTPException(422, "mode must be DRY_RUN or COMMIT")
    batch = stage_import(db, body.rows, filename=body.filename, mode=body.mode,
                         actor_request=request)
    db.commit()
    rows = db.execute(
        select(RtaResultRow).where(RtaResultRow.batch_id == batch.id)
        .order_by(RtaResultRow.row_no)
    ).scalars().all()
    return {
        "batch_id": str(batch.id),
        "state": batch.state,
        "mode": batch.mode,
        "row_count": batch.row_count,
        "rows": [
            {"row_no": r.row_no, "raw_status": r.raw_status,
             "normalized_status": r.normalized_status, "match_status": r.match_status,
             "match_detail": r.match_detail,
             "matched_exam_id": str(r.matched_exam_id) if r.matched_exam_id else None}
            for r in rows
        ],
    }


@router.post("/results/batches/{batch_id}/commit")
def results_commit(batch_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_scope("results"))):
    try:
        batch = commit_batch(db, batch_id, approver=request.state.user.email, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"batch_id": str(batch.id), "state": batch.state}


@router.get("/results/batches")
def list_batches(db: Session = Depends(get_db), user=Depends(require_scope("results"))):
    rows = db.execute(
        select(RtaImportBatch).order_by(RtaImportBatch.created_at.desc()).limit(50)
    ).scalars().all()
    return [{"id": str(b.id), "filename": b.filename, "state": b.state, "mode": b.mode,
             "row_count": b.row_count, "error_count": b.error_count,
             "created_at": b.created_at} for b in rows]


@router.get("/investigations")
def list_investigations(db: Session = Depends(get_db),
                        user=Depends(require_scope("investigations"))):
    rows = db.execute(
        select(FailureInvestigation).order_by(FailureInvestigation.created_at.desc()).limit(100)
    ).scalars().all()
    out = []
    for c in rows:
        attempts = db.execute(
            select(InvestigationAttempt).where(InvestigationAttempt.case_id == c.id)
        ).scalars().all()
        evidence = db.execute(
            select(InvestigationEvidence).where(InvestigationEvidence.case_id == c.id)
        ).scalars().all()
        out.append({
            "id": str(c.id),
            "student_id": str(c.student_id),
            "state": c.state,
            "streak_start": str(c.streak_start_exam_id) if c.streak_start_exam_id else None,
            "anchor": str(c.streak_anchor_exam_id),
            "owner_id": str(c.owner_id) if c.owner_id else None,
            "attempts": [{"exam_id": str(a.exam_id), "recording_status": a.recording_status,
                          "review_status": a.review_status} for a in attempts],
            "evidence": [{"source_type": e.source_type, "certainty": e.certainty,
                          "observation": e.observation} for e in evidence],
        })
    return out


class AssignBody(BaseModel):
    owner_id: uuid.UUID


@router.post("/investigations/{case_id}/assign")
def assign(case_id: uuid.UUID, body: AssignBody, request: Request,
           db: Session = Depends(get_db), user=Depends(require_scope("investigations"))):
    try:
        case = assign_case(db, case_id, body.owner_id, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(case.id), "state": case.state}


class ResolveBody(BaseModel):
    resolution: str


@router.post("/investigations/{case_id}/resolve")
def resolve(case_id: uuid.UUID, body: ResolveBody, request: Request,
            db: Session = Depends(get_db), user=Depends(require_scope("investigations"))):
    try:
        case = resolve_case(db, case_id, body.resolution, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(case.id), "state": case.state}


class EvidenceBody(BaseModel):
    source_type: str = "NOTE"
    source_id: str = ""
    observation: str
    certainty: str = "OBSERVED"


@router.post("/investigations/{case_id}/evidence")
def evidence(case_id: uuid.UUID, body: EvidenceBody, request: Request,
             db: Session = Depends(get_db), user=Depends(require_scope("investigations"))):
    try:
        ev = add_evidence(db, case_id, source_type=body.source_type, source_id=body.source_id,
                          observation=body.observation, certainty=body.certainty,
                          actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(ev.id), "certainty": ev.certainty}

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.registry import Centre, CentreAlias, ExamType, Language, Linguist, Student
from app.services.analytics import cohort_analytics, student_analytics

router = APIRouter(tags=["registry"])


@router.get("/students")
def list_students(q: str | None = None, db: Session = Depends(get_db),
                  user=Depends(require_scope("students"))):
    query = select(Student).order_by(Student.tfn).limit(200)
    if q:
        query = query.where(Student.tfn.contains(q) | Student.name.contains(q))
    rows = db.execute(query).scalars().all()
    return [
        {"id": str(s.id), "tfn": s.tfn, "name": s.name,
         "history_completeness": s.history_completeness}
        for s in rows
    ]


@router.get("/students/analytics")
def students_cohort(db: Session = Depends(get_db), user=Depends(require_scope("analytics"))):
    return cohort_analytics(db)


@router.get("/students/{student_id}/history")
def student_history(student_id: uuid.UUID, db: Session = Depends(get_db),
                    user=Depends(require_scope("students"))):
    st = db.get(Student, student_id)
    if st is None:
        raise HTTPException(404, "student not found")
    from app.models.ops import Assignment, Examination
    from app.models.quality import ResultRevision
    exams = db.execute(
        select(Examination).where(Examination.student_id == st.id)
        .order_by(Examination.start_utc)
    ).scalars().all()
    centre_map = {c.id: c for c in db.execute(select(Centre)).scalars().all()}
    out = []
    for e in exams:
        revs = db.execute(
            select(ResultRevision).where(ResultRevision.exam_id == e.id)
            .order_by(ResultRevision.effective_at)
        ).scalars().all()
        assignments = db.execute(
            select(Assignment).where(Assignment.exam_id == e.id)
        ).scalars().all()
        out.append({
            "exam_ref": e.exam_ref,
            "start_utc": e.start_utc,
            "centre": centre_map[e.centre_id].code,
            "operational_state": e.operational_state,
            "official_outcome": e.official_outcome,
            "assignments": [{"linguist_id": str(a.linguist_id), "role": a.role, "state": a.state}
                            for a in assignments],
            "result_revisions": [
                {"id": str(r.id), "status": r.normalized_status, "effective_at": r.effective_at,
                 "supersedes_id": str(r.supersedes_id) if r.supersedes_id else None}
                for r in revs
            ],
        })
    return {
        "student": {"id": str(st.id), "tfn": st.tfn, "name": st.name},
        "analytics": student_analytics(db, st.id),
        "exams": out,
    }


class IdentityCorrection(BaseModel):
    tfn: str | None = None
    name: str | None = None
    reason: str


@router.post("/students/{student_id}/identity-correction")
def identity_correction(student_id: uuid.UUID, body: IdentityCorrection,
                        db: Session = Depends(get_db), user=Depends(require_scope("students"))):
    st = db.get(Student, student_id)
    if st is None:
        raise HTTPException(404, "student not found")
    changes = {}
    if body.tfn and body.tfn != st.tfn:
        changes["tfn"] = {"from": st.tfn, "to": body.tfn}
        st.tfn = body.tfn
    if body.name:
        changes["name"] = {"from": st.name, "to": body.name}
        st.name = body.name
    db.commit()
    return {"updated": changes, "audited": True, "reason": body.reason}


@router.get("/linguists")
def list_linguists(db: Session = Depends(get_db), user=Depends(require_scope("linguists"))):
    rows = db.execute(select(Linguist).order_by(Linguist.code)).scalars().all()
    return [
        {"id": str(r.id), "code": r.code, "name": r.name, "timezone": r.timezone,
         "country": r.country, "status": r.status, "approval_state": r.approval_state,
         "qa_quality": float(r.qa_quality), "reliability": float(r.reliability),
         "punctuality": float(r.punctuality), "assignments_30d": r.assignments_30d}
        for r in rows
    ]


@router.get("/centres")
def list_centres(db: Session = Depends(get_db), user=Depends(require_scope("centres"))):
    rows = db.execute(select(Centre).order_by(Centre.code)).scalars().all()
    aliases = {}
    for a in db.execute(select(CentreAlias)).scalars().all():
        aliases.setdefault(str(a.centre_id), []).append(a.normalized_alias)
    return [
        {"id": str(c.id), "code": c.code, "name": c.name, "district": c.district,
         "status": c.status, "aliases": aliases.get(str(c.id), [])}
        for c in rows
    ]


@router.get("/languages")
def list_languages(db: Session = Depends(get_db), user=Depends(require_scope("students"))):
    rows = db.execute(select(Language).order_by(Language.code)).scalars().all()
    return [{"id": str(r.id), "code": r.code, "name": r.name, "dialect": r.dialect,
             "status": r.status} for r in rows]


@router.get("/exam-types")
def list_exam_types(db: Session = Depends(get_db), user=Depends(require_scope("students"))):
    rows = db.execute(select(ExamType)).scalars().all()
    return [{"id": str(t.id), "code": t.code, "name": t.name,
             "default_duration_minutes": t.default_duration_minutes,
             "requires_recording": t.requires_recording} for t in rows]

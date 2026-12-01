from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_scope
from app.models.iam import ReportSnapshot
from app.services.kpis import dashboard_summary
from app.worker.runner import enqueue

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def summary(db: Session = Depends(get_db), user=Depends(require_scope("dashboard"))):
    return dashboard_summary(db)


class DailyReportOut(BaseModel):
    report_type: str
    as_of: datetime
    data: dict


@router.get("/reports/daily")
def daily(date_filter: date | None = None, db: Session = Depends(get_db),
          user=Depends(require_scope("reports"))):
    snaps = db.execute(
        select(ReportSnapshot).where(ReportSnapshot.report_type == "DAILY_OPERATIONS")
        .order_by(ReportSnapshot.as_of.desc()).limit(30)
    ).scalars().all()
    return [
        {"as_of": s.as_of, "data": s.data, "scope": s.scope}
        for s in snaps
    ]


@router.post("/reports/daily/{day}/regenerate")
def regenerate(day: date, db: Session = Depends(get_db),
               user=Depends(require_scope("reports"))):
    enqueue(db, type="reports.daily",
            idempotency_key=f"reports.daily:manual:{day.isoformat()}:{datetime.now(UTC).hour}")
    db.commit()
    return {"queued": True, "day": day.isoformat()}

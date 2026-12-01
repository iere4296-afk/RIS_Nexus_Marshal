"""Executive KPI aggregation (M01) — every number from the database, with denominators."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.finance import MonthlyObligation
from app.models.iam import Job
from app.models.ops import Asset, BookingCandidate, Examination, Incident
from app.models.quality import FailureInvestigation
from app.models.registry import Centre, Linguist, Student
from app.services.analytics import cohort_analytics
from app.services.device_health import asset_current_state


def dashboard_summary(db: Session) -> dict:
    now = datetime.now(UTC)
    today_start = now - timedelta(hours=24)

    exams_today = db.execute(
        select(Examination).where(
            Examination.start_utc >= today_start - timedelta(hours=12),
            Examination.start_utc < today_start + timedelta(hours=24),
        )
    ).scalars().all()

    state_counts: dict[str, int] = {}
    for e in exams_today:
        state_counts[e.operational_state] = state_counts.get(e.operational_state, 0) + 1

    inbox_pending = db.execute(
        select(func.count(BookingCandidate.id)).where(
            BookingCandidate.state.in_(["PARSED", "NEEDS_REVIEW"])
        )
    ).scalar_one()

    open_investigations = db.execute(
        select(func.count(FailureInvestigation.id)).where(
            FailureInvestigation.state.notin_(["CLOSED"])
        )
    ).scalar_one()

    open_incidents = db.execute(
        select(func.count(Incident.id)).where(Incident.status == "OPEN")
    ).scalar_one()

    linguists = db.execute(select(Linguist)).scalars().all()
    devices = db.execute(select(Asset)).scalars().all()
    device_states = [asset_current_state(db, a) for a in devices]
    ready = sum(1 for d in device_states if d["exam_readiness"] == "READY")

    liabilities: dict[str, str] = {}
    for oblig in db.execute(select(MonthlyObligation)).scalars().all():
        if oblig.status in ("PAID", "SETTLED"):
            continue
        liabilities[oblig.currency] = (
            liabilities.get(oblig.currency, "0")
        )

    analytics = cohort_analytics(db)

    return {
        "metric_version": "v1",
        "generated_at": now.isoformat(),
        "exams_today": {
            "total": len(exams_today),
            "by_state": state_counts,
        },
        "booking_inbox": {"pending": inbox_pending},
        "students": {"total": db.execute(select(func.count(Student.id))).scalar_one()},
        "linguists": {
            "total": len(linguists),
            "active": sum(1 for lg in linguists if lg.status == "ACTIVE"),
        },
        "centres": {"total": db.execute(select(func.count(Centre.id))).scalar_one()},
        "devices": {
            "total": len(devices),
            "ready": ready,
            "at_risk": len(devices) - ready,
        },
        "investigations": {"open": open_investigations},
        "incidents": {"open": open_incidents},
        "student_analytics": {
            "overall_pass_rate": analytics["overall_pass_rate"],
            "overall_fail_rate": analytics["overall_fail_rate"],
            "triple_failure_case_rate": analytics["triple_failure_case_rate"],
        },
        "finance_outstanding_by_currency": liabilities,
        "jobs_pending": db.execute(
            select(func.count(Job.id)).where(Job.state.in_(["PENDING", "RUNNING"]))
        ).scalar_one(),
        "operational_alerts": build_alerts(db),
    }


def build_alerts(db: Session) -> list[dict]:
    alerts = []
    pending = db.execute(
        select(BookingCandidate).where(BookingCandidate.state == "NEEDS_REVIEW").limit(10)
    ).scalars().all()
    for c in pending:
        alerts.append({
            "severity": "WARNING",
            "type": "BOOKING_NEEDS_REVIEW",
            "message": f"Booking candidate {str(c.id)[:8]} requires review "
                       f"({'; '.join(c.validation_issues.get('issues', []))})",
            "ref": str(c.id),
        })
    at_risk = [
        a for a in
        (asset_current_state(db, a) for a in db.execute(select(Asset)).scalars().all())
        if a["exam_readiness"] != "READY"
    ]
    for d in at_risk[:10]:
        alerts.append({
            "severity": "WARNING",
            "type": "DEVICE_RISK",
            "message": f"Device {d['asset_tag']}: {', '.join(d['risk_flags'])}",
            "ref": None,
        })
    cases = db.execute(
        select(FailureInvestigation).where(FailureInvestigation.state.notin_(["CLOSED"])).limit(10)
    ).scalars().all()
    for case in cases:
        alerts.append({
            "severity": "CRITICAL",
            "type": "TRIPLE_FAILURE_OPEN",
            "message": f"Investigation {str(case.id)[:8]} open for student "
                       f"{str(case.student_id)[:8]}",
            "ref": str(case.id),
        })
    return alerts

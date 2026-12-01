"""CEO AI assistant (M27) — grounded, read-only, typed tools only.

No arbitrary SQL, no write tools, no invented metrics. Every answer cites the tool
result rows used. Without an approved LLM provider the deterministic rules-based
tool answer is returned (still grounded and honest).
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import MonthlyObligation, PaymentDeferral
from app.models.ops import Asset, Examination
from app.models.quality import FailureInvestigation
from app.models.registry import Student
from app.services.analytics import cohort_analytics
from app.services.kpis import dashboard_summary


@dataclass
class AssistantAnswer:
    question: str
    tool_used: str
    answer: str
    evidence: list[dict]
    certainty: str = "OBSERVED"


def _tool_dashboard(db: Session) -> dict:
    return dashboard_summary(db)


def _tool_student_history(db: Session, tfn: str) -> dict:
    st = db.execute(select(Student).where(Student.tfn == tfn)).scalar_one_or_none()
    if st is None:
        return {"found": False, "tfn": tfn}
    exams = db.execute(
        select(Examination).where(Examination.student_id == st.id)
        .order_by(Examination.start_utc)
    ).scalars().all()
    return {
        "found": True,
        "tfn": st.tfn,
        "name": st.name,
        "history_completeness": st.history_completeness,
        "attempts": [
            {
                "exam_ref": e.exam_ref,
                "date": e.start_utc.date().isoformat(),
                "operational_state": e.operational_state,
                "official_outcome": e.official_outcome,
            }
            for e in exams
        ],
    }


def _tool_open_cases(db: Session) -> list[dict]:
    cases = db.execute(
        select(FailureInvestigation).where(FailureInvestigation.state.notin_(["CLOSED"]))
    ).scalars().all()
    return [
        {"case_id": str(c.id)[:8], "student_id": str(c.student_id)[:8],
         "state": c.state, "opened": c.created_at.date().isoformat()}
        for c in cases
    ]


def _tool_outstanding_liability(db: Session) -> list[dict]:
    obligs = db.execute(select(MonthlyObligation)).scalars().all()
    rows = []
    for o in obligs:
        if o.status in ("PAID", "SETTLED"):
            continue
        deferrals = db.execute(
            select(PaymentDeferral).where(PaymentDeferral.obligation_id == o.id)
        ).scalars().all()
        rows.append({
            "earnings_month": o.earnings_month,
            "currency": o.currency,
            "amount": str(o.amount),
            "status": o.status,
            "original_cycle": o.original_cycle,
            "earliest_cycle": o.earliest_cycle,
            "deferral_count": len(deferrals),
        })
    return rows


def _tool_device_risk(db: Session) -> list[dict]:
    from app.services.device_health import asset_current_state
    return [
        {**asset_current_state(db, a), "asset_id": str(a.id)}
        for a in db.execute(select(Asset)).scalars().all()
        if asset_current_state(db, a)["risk_flags"]
    ]


def answer(db: Session, question: str) -> AssistantAnswer:
    q = question.lower()

    if "outstanding" in q or "liability" in q or "deferred" in q:
        rows = _tool_outstanding_liability(db)
        totals: dict[str, float] = {}
        for r in rows:
            totals[r["currency"]] = totals.get(r["currency"], 0.0) + float(r["amount"])
        parts = [f"{v:,.2f} {k}" for k, v in sorted(totals.items())] or ["no outstanding obligations"]
        return AssistantAnswer(
            question=question,
            tool_used="outstanding_liability",
            answer="Outstanding unsettled liability by currency (currencies are never mixed): "
                   + "; ".join(parts) + ".",
            evidence=rows,
        )
    if "three consecutive" in q or "investigation" in q or "failure case" in q:
        rows = _tool_open_cases(db)
        return AssistantAnswer(
            question=question,
            tool_used="open_investigations",
            answer=f"There are {len(rows)} open repeated-failure investigation(s). "
                   "Cases are opened only on the third consecutive verified official failure.",
            evidence=rows,
        )
    if "tfn" in q or "student" in q:
        for token in q.replace(",", " ").split():
            if token.isdigit() and 6 <= len(token) <= 15:
                res = _tool_student_history(db, token)
                if res.get("found"):
                    outs = [a["official_outcome"] for a in res["attempts"]]
                    return AssistantAnswer(
                        question=question,
                        tool_used="student_history",
                        answer=f"Student {res['tfn']} ({res['name'] or 'unnamed'}) has "
                               f"{len(res['attempts'])} recorded attempt(s); outcomes: {outs}. "
                               f"History completeness: {res['history_completeness']}.",
                        evidence=[res],
                    )
                return AssistantAnswer(
                    question=question,
                    tool_used="student_history",
                    answer=f"No student found for TFN {token}.",
                    evidence=[res],
                )
        summary = cohort_analytics(db)
        return AssistantAnswer(
            question=question,
            tool_used="cohort_analytics",
            answer="Student cohort: overall pass rate "
                   f"{summary['overall_pass_rate']['rate']} ({summary['overall_pass_rate']['numerator']}"
                   f"/{summary['overall_pass_rate']['denominator']}), fail rate "
                   f"{summary['overall_fail_rate']['rate']}.",
            evidence=[{k: summary[k] for k in ("candidate_count", "decided_attempts",
                                               "overall_pass_rate", "overall_fail_rate")}],
        )
    if "device" in q:
        rows = _tool_device_risk(db)
        return AssistantAnswer(
            question=question,
            tool_used="device_risk",
            answer=f"{len(rows)} device(s) currently carry risk flags. Telemetry, Teams "
                   "presence and exam readiness remain distinct signals.",
            evidence=rows,
        )
    summary = _tool_dashboard(db)
    return AssistantAnswer(
        question=question,
        tool_used="dashboard_summary",
        answer=(
            f"Today: {summary['exams_today']['total']} exam(s) "
            f"({summary['exams_today']['by_state']}); booking inbox pending "
            f"{summary['booking_inbox']['pending']}; devices ready "
            f"{summary['devices']['ready']}/{summary['devices']['total']}; "
            f"open investigations {summary['investigations']['open']}."
        ),
        evidence=[{k: summary[k] for k in ("exams_today", "booking_inbox", "devices",
                                           "investigations", "student_analytics")}],
    )

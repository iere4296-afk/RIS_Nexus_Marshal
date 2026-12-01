"""Registered job handlers: daily report, inbox sync, offers expiry, recording alerts,
invoice reminders, device risk scan, cycle close."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.iam import ReportSnapshot
from app.models.ops import BookingMessage
from app.services.device_health import pre_exam_risk_scan
from app.services.eligibility import evaluate_exam  # noqa: F401 (kept for API use)
from app.services.finance_cycle import close_cycle
from app.services.investigations import on_result_revision  # noqa: F401
from app.services.kpis import dashboard_summary
from app.services.media_qa import detect_missing_recordings
from app.services.notifications import notify_roles
from app.services.offers import expire_stale_offers
from app.services.timeutil import dubai_local
from app.worker.runner import handler


@handler("inbox.sync_mock")
def inbox_sync_mock(db: Session, payload: dict) -> None:
    from app.integrations.mock_adapters import fetch_mock_inbox
    from app.services.booking_intake import ingest_message
    existing = {
        m.provider_message_id
        for m in db.execute(select(BookingMessage)).scalars().all()
    }
    for msg in fetch_mock_inbox():
        if msg.provider_message_id in existing:
            continue
        ingest_message(
            db,
            mailbox_id="demo-inbox",
            provider_message_id=msg.provider_message_id,
            sender=msg.sender,
            subject=msg.subject,
            body=msg.body,
            received_at=msg.received_at,
        )
    db.flush()


@handler("offers.expire_stale")
def offers_expire(db: Session, payload: dict) -> None:
    expire_stale_offers(db)


@handler("recordings.detect_missing")
def recordings_missing(db: Session, payload: dict) -> None:
    detect_missing_recordings(db)


@handler("devices.risk_scan")
def devices_risk_scan(db: Session, payload: dict) -> None:
    flagged = pre_exam_risk_scan(db)
    for item in flagged:
        notify_roles(
            db,
            event_key=f"device.risk:{item['asset_tag']}:{item['risk_flags'] and len(item['risk_flags'])}",
            roles=["RIS_MANAGER", "OPERATOR"],
            subject=f"Device risk: {item['asset_tag']}",
            body="Risk flags: " + ", ".join(item["risk_flags"]) + ". " + item["caveat"],
            template_code="DEVICE_RISK",
        )


@handler("reports.daily")
def daily_report(db: Session, payload: dict) -> None:
    summary = dashboard_summary(db)
    snapshot = ReportSnapshot(
        report_type="DAILY_OPERATIONS",
        as_of=datetime.now(UTC),
        scope="all",
        data=summary,
    )
    db.add(snapshot)
    notify_roles(
        db,
        event_key=f"report.daily:{snapshot.as_of.date().isoformat()}",
        roles=["CEO"],
        subject=f"RIS Nexus daily report — {dubai_local(snapshot.as_of).strftime('%Y-%m-%d %H:%M')} Dubai",
        body="Daily operations report generated (scheduled default 17:05 Dubai). "
             f"Exams today: {summary['exams_today']['total']}. Alerts: "
             f"{len(summary['operational_alerts'])}.",
        template_code="DAILY_REPORT",
    )


@handler("invoice.reminders")
def invoice_reminders(db: Session, payload: dict) -> None:
    """Remind before and after the invoice deadline (deduplicated by event key)."""
    from app.models.finance import InvoiceRecord, MonthlyObligation
    from app.models.registry import Linguist
    from app.services.finance import deadline_dt
    from app.services.notifications import notify_user

    now = datetime.now(UTC)
    for oblig in db.execute(
        select(MonthlyObligation).where(MonthlyObligation.status == "PENDING_INVOICE")
    ).scalars().all():
        inv = db.execute(
            select(InvoiceRecord).where(InvoiceRecord.obligation_id == oblig.id)
        ).scalar_one_or_none()
        if inv is not None and inv.submission_state != "NOT_RECEIVED":
            continue
        deadline = deadline_dt(oblig.earnings_month)
        delta = deadline - now
        if timedelta(days=0) < delta <= timedelta(days=7):
            linguist = db.get(Linguist, oblig.linguist_id)
            if linguist is None or linguist.user_id is None:
                continue
            notify_user(
                db,
                event_key=f"invoice.reminder.pre:{oblig.id}",
                recipient_id=linguist.user_id,
                subject=f"Invoice due {dubai_local(deadline).date().isoformat()} for "
                        f"{oblig.earnings_month}",
                body=f"Your {oblig.earnings_month} invoice ({oblig.amount} {oblig.currency}) "
                     "is due by the 3rd of the following month. Upload via the portal.",
                template_code="INVOICE_REMINDER",
            )
        elif delta <= timedelta(days=0) and delta > timedelta(days=-30):
            linguist = db.get(Linguist, oblig.linguist_id)
            if linguist is None or linguist.user_id is None:
                continue
            notify_user(
                db,
                event_key=f"invoice.reminder.post:{oblig.id}",
                recipient_id=linguist.user_id,
                subject=f"Overdue invoice for {oblig.earnings_month}",
                body="The invoice deadline has passed. Payment moves to the next quarterly "
                     "cycle until a valid invoice is approved.",
                template_code="INVOICE_OVERDUE",
            )


@handler("finance.close_cycle")
def finance_close_cycle(db: Session, payload: dict) -> None:
    cycle = payload.get("cycle")
    if not cycle:
        return
    close_cycle(db, cycle)

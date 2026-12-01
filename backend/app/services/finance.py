"""Quarterly payment engine — blueprint §8, M21/M23.

Original cycle is immutable; every deferral is an appended row with reason and policy
version. All amounts are Decimal (Numeric(18,4)); currencies never mixed.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.finance import (
    AccrualEntry,
    FxQuote,
    LinguistContract,
    MonthlyObligation,
    MonthlyObligationEntry,
    PaymentCycle,
    PaymentDeferral,
)
from app.services.timeutil import deadline_dt, dubai_local, to_utc

COUNTRY_QUARTERS = {
    12: ("Y+1", 3),
    1: ("Y", 3),
    2: ("Y", 3),
    3: ("Y", 6),
    4: ("Y", 6),
    5: ("Y", 6),
    6: ("Y", 9),
    7: ("Y", 9),
    8: ("Y", 9),
    9: ("Y", 12),
    10: ("Y", 12),
    11: ("Y", 12),
}


def original_cycle(earnings_month: str) -> str:
    """`2027-01` -> `2027-03`; December rolls to next year's March (§8.4)."""
    year, month = (int(p) for p in earnings_month.split("-"))
    offset, payout = COUNTRY_QUARTERS[month]
    year += 1 if offset == "Y+1" else 0
    return f"{year:04d}-{payout:02d}"


def next_cycle(cycle: str) -> str:
    """Advance a cycle by exactly three calendar months."""
    year, month = (int(p) for p in cycle.split("-"))
    total = (year * 12 + (month - 1)) + 3
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def cycle_order(cycle: str) -> int:
    y, m = cycle.split("-")
    return int(y) * 12 + int(m) - 1


def ensure_cycle(db: Session, payout_month: str) -> PaymentCycle:
    cyc = db.execute(
        select(PaymentCycle).where(PaymentCycle.payout_month == payout_month)
    ).scalar_one_or_none()
    if cyc is None:
        # Cut-off = 25th of payout month, Dubai local (configurable pending finance approval).
        y, m = (int(p) for p in payout_month.split("-"))
        cyc = PaymentCycle(
            payout_month=payout_month,
            cutoff_at=to_utc(datetime(y, m, 25, 23, 59, 59)),
            transfer_date=f"{payout_month}-28",
            close_at=to_utc(datetime(y, m, 28, 23, 59, 59)),
            state="OPEN",
        )
        db.add(cyc)
        db.flush()
    return cyc


def cycle_cutoff(db: Session, cycle: str) -> datetime:
    cyc = ensure_cycle(db, cycle)
    return cyc.cutoff_at or deadline_dt(cycle)


def current_cycle(at: datetime | None = None) -> str:
    now = at or datetime.now()
    return dubai_local(now).strftime("%Y-%m")


def get_active_contract(db: Session, linguist_id: uuid.UUID, at: datetime) -> LinguistContract | None:
    rows = db.execute(
        select(LinguistContract)
        .where(
            LinguistContract.linguist_id == linguist_id,
            LinguistContract.state == "PUBLISHED",
            LinguistContract.effective_from <= at,
        )
        .order_by(LinguistContract.effective_from.desc(), LinguistContract.version.desc())
    ).scalars().all()
    for c in rows:
        if c.effective_to is None or c.effective_to > at:
            return c
    return None


def post_accrual(
    db: Session,
    *,
    assignment_id: uuid.UUID | None,
    contract: LinguistContract,
    rule_amount: Decimal,
    amount_type: str,
    base_amount: Decimal,
    service_month: str,
    entry_kind: str = "ACCRUAL",
    idempotency_key: str | None = None,
    actor_request=None,
) -> AccrualEntry:
    key = idempotency_key or f"{assignment_id}:{service_month}:{entry_kind}:{contract.id}"
    existing = db.execute(
        select(AccrualEntry).where(AccrualEntry.idempotency_key == key)
    ).scalar_one_or_none()
    if existing:
        return existing
    if amount_type == "PERCENT":
        amount = (base_amount * rule_amount / Decimal(100)).quantize(Decimal("0.0001"))
    else:
        amount = rule_amount.quantize(Decimal("0.0001"))
    entry = AccrualEntry(
        assignment_id=assignment_id,
        contract_id=contract.id,
        rule_id=None,
        linguist_id=contract.linguist_id,
        earnings_month=service_month,
        amount=amount,
        currency=contract.currency,
        entry_kind=entry_kind,
        calculation={
            "amount_type": amount_type,
            "rule_amount": str(rule_amount),
            "base_amount": str(base_amount),
            "contract_version": contract.version,
        },
        idempotency_key=key,
    )
    db.add(entry)
    db.flush()
    audit(db, actor_request, "finance.accrual_posted", "accrual_entry", entry.id,
          {"amount": str(amount), "currency": entry.currency, "month": service_month})
    return entry


def consolidate_obligation(db: Session, linguist_id: uuid.UUID, earnings_month: str,
                           actor_request=None) -> MonthlyObligation:
    """Group all accrual/adjustment entries for one linguist+month+currency into one liability."""
    entries = db.execute(
        select(AccrualEntry).where(
            AccrualEntry.linguist_id == linguist_id,
            AccrualEntry.earnings_month == earnings_month,
        )
    ).scalars().all()
    by_currency: dict[str, list[AccrualEntry]] = {}
    for e in entries:
        by_currency.setdefault(e.currency, []).append(e)

    created: list[MonthlyObligation] = []
    for currency, rows in by_currency.items():
        total = sum((Decimal(str(r.amount)) for r in rows), Decimal("0"))
        oblig = db.execute(
            select(MonthlyObligation).where(
                MonthlyObligation.linguist_id == linguist_id,
                MonthlyObligation.earnings_month == earnings_month,
                MonthlyObligation.currency == currency,
            )
        ).scalar_one_or_none()
        orig = original_cycle(earnings_month)
        if oblig is None:
            oblig = MonthlyObligation(
                linguist_id=linguist_id,
                earnings_month=earnings_month,
                currency=currency,
                original_cycle=orig,
                earliest_cycle=orig,
                amount=total,
                status="PENDING_INVOICE",
            )
            oblig.original_cycle_id = ensure_cycle(db, orig).id
            oblig.earliest_cycle_id = ensure_cycle(db, orig).id
            db.add(oblig)
            db.flush()
            audit(db, actor_request, "finance.obligation_created", "monthly_obligation",
                  oblig.id, {"amount": str(total), "currency": currency})
        else:
            oblig.amount = total
        for r in rows:
            db.add(MonthlyObligationEntry(obligation_id=oblig.id, accrual_entry_id=r.id))
        created.append(oblig)
    return created[0] if created else None


def aed_equivalent(db: Session, amount: Decimal, currency: str) -> Decimal:
    if currency == "AED":
        return amount
    quote = db.execute(
        select(FxQuote)
        .where(FxQuote.base_currency == currency, FxQuote.quote_currency == "AED")
        .order_by(FxQuote.observed_at.desc())
    ).scalars().first()
    if quote is None:
        return Decimal("0")
    return (amount * Decimal(str(quote.rate))).quantize(Decimal("0.0001"))


def defer(
    db: Session,
    obligation: MonthlyObligation,
    evaluated_cycle: str,
    reason: str,
    policy_version: str = "finance-policy-v1",
    detail: str = "",
    actor_request=None,
) -> PaymentDeferral:
    """Append-only deferral: earliest eligible cycle advances by exactly one quarter."""
    nxt = next_cycle(evaluated_cycle)
    existing = db.execute(
        select(PaymentDeferral).where(
            PaymentDeferral.obligation_id == obligation.id,
            PaymentDeferral.evaluated_cycle == evaluated_cycle,
            PaymentDeferral.reason == reason,
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    d = PaymentDeferral(
        obligation_id=obligation.id,
        evaluated_cycle=evaluated_cycle,
        next_cycle=nxt,
        reason=reason,
        amount=obligation.amount,
        policy_version=policy_version,
        detail=detail,
    )
    db.add(d)
    if cycle_order(nxt) > cycle_order(obligation.earliest_cycle):
        obligation.earliest_cycle = nxt
        obligation.earliest_cycle_id = ensure_cycle(db, nxt).id
    db.flush()
    audit(db, actor_request, "finance.deferral", "monthly_obligation", obligation.id,
          {"evaluated_cycle": evaluated_cycle, "next_cycle": nxt, "reason": reason})
    return d

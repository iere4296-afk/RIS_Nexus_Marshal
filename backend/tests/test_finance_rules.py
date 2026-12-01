"""Blueprint §8.5 worked scenarios — required finance regression tests.

Every test creates its own linguist + contract so tests are fully independent.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import (
    ContractFeeRule,
    InvoiceRecord,
    LinguistContract,
    MonthlyObligation,
    PaymentAllocation,
    PaymentDeferral,
)
from app.models.registry import Linguist
from app.services.finance import (
    consolidate_obligation,
    next_cycle,
    original_cycle,
    post_accrual,
)
from app.services.finance_cycle import (
    approve_batch,
    close_cycle,
    create_batch,
    export_batch,
    reconcile_transfer,
    run_cycle,
)
from app.services.invoices import review_invoice, submit_invoice
from app.services.timeutil import deadline_dt, dubai_local


def _days(n):
    return timedelta(days=n)


@pytest.fixture
def scenario(db: Session):
    """Factory: (linguist, contract) pairs created fresh per test."""
    def make(currency: str = "AED"):
        ling = Linguist(
            code=f"FT-{uuid.uuid4().hex[:8].upper()}",
            name=f"Finance Test {uuid.uuid4().hex[:4]}",
            timezone="Asia/Dubai",
            status="ACTIVE",
            approval_state="APPROVED",
        )
        db.add(ling)
        db.flush()
        contract = LinguistContract(
            linguist_id=ling.id, version=1, currency=currency,
            effective_from=datetime(2026, 11, 1, tzinfo=UTC),
            state="PUBLISHED",
        )
        db.add(contract)
        db.flush()
        db.add(ContractFeeRule(contract_id=contract.id, service_state="COMPLETED",
                               role="PRIMARY", amount=Decimal("1000"), amount_type="FIXED"))
        db.flush()
        return ling, contract

    yield make
    db.rollback()


def _accrue(db, ling, contract, month: str, amount="1000"):
    entry = post_accrual(
        db,
        assignment_id=None,
        contract=contract,
        rule_amount=Decimal(amount),
        amount_type="FIXED",
        base_amount=Decimal("0"),
        service_month=month,
        idempotency_key=f"test:{ling.code}:{month}:{amount}:{uuid.uuid4().hex[:6]}",
    )
    consolidate_obligation(db, ling.id, month)
    return entry


def _obligation(db, ling, month) -> MonthlyObligation:
    return db.execute(
        select(MonthlyObligation).where(
            MonthlyObligation.linguist_id == ling.id,
            MonthlyObligation.earnings_month == month,
        )
    ).scalars().one()


def _submit(db, oblig, amount, *, received_at, channel="PORTAL_UPLOAD", tag=""):
    return submit_invoice(
        db, oblig, channel=channel, file_name="inv.pdf",
        content_hash=f"{oblig.id}:{tag}", amount=Decimal(str(amount)),
        currency=oblig.currency, received_at=received_at,
    )


def _approve(db, oblig):
    from app.models.iam import User
    finance_user = db.execute(
        select(User).where(User.email == "finance@tkc-demo.ae")
    ).scalars().one()
    inv = db.execute(
        select(InvoiceRecord).where(InvoiceRecord.obligation_id == oblig.id)
    ).scalars().one()
    return review_invoice(db, inv.id, finance_user.id, "APPROVED", "test")


def _admin(db):
    from app.models.iam import User
    return db.execute(select(User).where(User.email == "admin@tkc-demo.ae")).scalars().one()


def _finance_user(db):
    from app.models.iam import User
    return db.execute(select(User).where(User.email == "finance@tkc-demo.ae")).scalars().one()


def test_original_and_next_cycle_math(db):
    assert original_cycle("2026-12") == "2027-03"
    assert original_cycle("2027-01") == "2027-03"
    assert original_cycle("2027-02") == "2027-03"
    assert original_cycle("2027-03") == "2027-06"
    assert original_cycle("2027-05") == "2027-06"
    assert original_cycle("2027-08") == "2027-09"
    assert original_cycle("2027-11") == "2027-12"
    assert next_cycle("2027-03") == "2027-06"
    assert next_cycle("2027-12") == "2028-03"


def test_invoice_deadline_is_third_of_following_month(db):
    local = dubai_local(deadline_dt("2027-01"))
    assert (local.year, local.month, local.day) == (2027, 2, 3)


def test_scenario_timely_all_three_eligible_3000(db, scenario):
    """§8.5 row 1: 1000 x 3 months timely/approved -> March 2027 eligible 3000."""
    ling, contract = scenario("AED")
    for month in ("2026-12", "2027-01", "2027-02"):
        _accrue(db, ling, contract, month)
        oblig = _obligation(db, ling, month)
        _submit(db, oblig, 1000, received_at=deadline_dt(month) - _days(2), tag=month)
        _approve(db, oblig)
    result = run_cycle(db, "2027-03")
    lines = [e for e in result["eligible"]
             if e["earnings_month"] in ("2026-12", "2027-01", "2027-02")]
    assert len(lines) == 3
    assert sum(Decimal(e["amount"]) for e in lines) == Decimal("3000")


def test_scenario_january_late_moves_to_june(db, scenario):
    """§8.5 row 2: January invoice Feb 5 -> March pays others; January earliest June."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-01", "1000")
    oblig = _obligation(db, ling, "2027-01")
    _submit(db, oblig, 1000, received_at=datetime(2027, 2, 5, 10, 0, tzinfo=UTC),
            tag="late")
    assert oblig.earliest_cycle == "2027-06"
    _approve(db, oblig)
    march = run_cycle(db, "2027-03")
    assert all(e["earnings_month"] != "2027-01" for e in march["eligible"])
    june = run_cycle(db, "2027-06")
    jan = [e for e in june["eligible"] if e["earnings_month"] == "2027-01"]
    assert jan and Decimal(jan[0]["amount"]) == Decimal("1000")


def test_scenario_missing_invoice_defers_only_its_month(db, scenario):
    """§8.5 row 3: Dec & Jan missing, Feb timely -> March pays only February."""
    ling, contract = scenario("AED")
    for m in ("2026-12", "2027-01", "2027-02"):
        _accrue(db, ling, contract, m)
    feb = _obligation(db, ling, "2027-02")
    _submit(db, feb, 1000, received_at=deadline_dt("2027-02") - _days(1), tag="feb")
    _approve(db, feb)
    result = run_cycle(db, "2027-03")
    months = [e["earnings_month"] for e in result["eligible"]]
    assert months == ["2027-02"]
    for m in ("2026-12", "2027-01"):
        oblig = _obligation(db, ling, m)
        assert oblig.earliest_cycle == "2027-06"
        deferrals = db.execute(
            select(PaymentDeferral).where(PaymentDeferral.obligation_id == oblig.id)
        ).scalars().all()
        assert any(d.reason == "MISSING_INVOICE" for d in deferrals)


def test_scenario_repeated_missing_invoice_january_to_september(db, scenario):
    """§8.5 row 4: January still missing at June cutoff -> September; never vanishes."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-01", "1000")
    oblig = _obligation(db, ling, "2027-01")
    run_cycle(db, "2027-03")
    assert oblig.earliest_cycle == "2027-06"
    run_cycle(db, "2027-06")
    assert oblig.earliest_cycle == "2027-09"
    assert Decimal(str(oblig.amount)) == Decimal("1000")
    run_cycle(db, "2027-09")
    assert Decimal(str(oblig.amount)) == Decimal("1000")


def test_scenario_deferred_then_valid_approved_by_september(db, scenario):
    """§8.5 row 5: deferred January valid+approved -> included at September."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-01", "1000")
    oblig = _obligation(db, ling, "2027-01")
    _submit(db, oblig, 1000, received_at=deadline_dt("2027-01") + _days(20), tag="late")
    _approve(db, oblig)
    assert oblig.earliest_cycle == "2027-06"
    run_cycle(db, "2027-06")
    september = run_cycle(db, "2027-09")
    jan = [e for e in september["eligible"] if e["earnings_month"] == "2027-01"]
    assert jan and Decimal(jan[0]["amount"]) == Decimal("1000")


def test_scenario_approved_batch_not_transferred_carries_to_next_quarter(db, scenario):
    """§8.5 row 6: approved but not transferred -> June, not April."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2026-12", "1000")
    oblig = _obligation(db, ling, "2026-12")
    _submit(db, oblig, 1000, received_at=deadline_dt("2026-12") - _days(2), tag="dec")
    _approve(db, oblig)
    batch = create_batch(db, "2027-03", created_by=_finance_user(db).id)
    alloc = db.execute(
        select(PaymentAllocation).where(
            PaymentAllocation.batch_id == batch.id,
            PaymentAllocation.obligation_id == oblig.id,
        )
    ).scalars().one()
    approve_batch(db, batch.id, approver=_admin(db).id)
    export_batch(db, batch.id)
    close_cycle(db, "2027-03")
    assert oblig.earliest_cycle == "2027-06"
    assert Decimal(str(alloc.amount)) == Decimal("1000")


def test_scenario_partial_transfer_residual_defers(db, scenario):
    """§8.5 row 7: partial transfer settles confirmed amount; residual deferred."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2026-12", "1000")
    oblig = _obligation(db, ling, "2026-12")
    _submit(db, oblig, 1000, received_at=deadline_dt("2026-12") - _days(2), tag="dec")
    _approve(db, oblig)
    batch = create_batch(db, "2027-03", created_by=_finance_user(db).id)
    alloc = db.execute(
        select(PaymentAllocation).where(
            PaymentAllocation.batch_id == batch.id,
            PaymentAllocation.obligation_id == oblig.id,
        )
    ).scalars().one()
    approve_batch(db, batch.id, approver=_admin(db).id)
    export_batch(db, batch.id)
    reconcile_transfer(
        db, batch.id, alloc.id, f"TRX-{uuid.uuid4().hex[:10]}",
        amount=Decimal("400"), settled_at=datetime(2027, 3, 27, tzinfo=UTC),
    )
    residual = db.execute(
        select(PaymentDeferral).where(
            PaymentDeferral.obligation_id == oblig.id,
            PaymentDeferral.reason == "PARTIAL_RESIDUAL",
        )
    ).scalars().all()
    assert residual


def test_november_late_rolls_to_next_year_march(db, scenario):
    """§8.5 row 8: November 2027 late invoice -> March 2028 earliest eligible."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-11", "1000")
    oblig = _obligation(db, ling, "2027-11")
    assert oblig.original_cycle == "2027-12"
    _submit(db, oblig, 1000, received_at=datetime(2028, 1, 5, tzinfo=UTC), tag="late")
    assert oblig.earliest_cycle == "2028-03"


def test_duplicate_transfer_reference_is_idempotent(db, scenario):
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2026-12", "1000")
    oblig = _obligation(db, ling, "2026-12")
    _submit(db, oblig, 1000, received_at=deadline_dt("2026-12") - _days(2), tag="dec")
    _approve(db, oblig)
    batch = create_batch(db, "2027-03", created_by=_finance_user(db).id)
    alloc = db.execute(
        select(PaymentAllocation).where(
            PaymentAllocation.batch_id == batch.id,
            PaymentAllocation.obligation_id == oblig.id,
        )
    ).scalars().one()
    approve_batch(db, batch.id, approver=_admin(db).id)
    export_batch(db, batch.id)
    ref = f"TRX-DUP-{uuid.uuid4().hex[:8]}"
    s1 = reconcile_transfer(
        db, batch.id, alloc.id, ref,
        amount=Decimal(str(alloc.amount)), settled_at=datetime(2027, 3, 27, tzinfo=UTC),
    )
    s2 = reconcile_transfer(
        db, batch.id, alloc.id, ref,
        amount=Decimal(str(alloc.amount)), settled_at=datetime(2027, 3, 27, tzinfo=UTC),
    )
    assert s1.id == s2.id


def test_settlement_cannot_exceed_approved_allocation(db, scenario):
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2026-12", "1000")
    oblig = _obligation(db, ling, "2026-12")
    _submit(db, oblig, 1000, received_at=deadline_dt("2026-12") - _days(2), tag="dec")
    _approve(db, oblig)
    batch = create_batch(db, "2027-03", created_by=_finance_user(db).id)
    alloc = db.execute(
        select(PaymentAllocation).where(
            PaymentAllocation.batch_id == batch.id,
            PaymentAllocation.obligation_id == oblig.id,
        )
    ).scalars().one()
    approve_batch(db, batch.id, approver=_admin(db).id)
    export_batch(db, batch.id)
    with pytest.raises(ValueError):
        reconcile_transfer(
            db, batch.id, alloc.id, f"TRX-OVER-{uuid.uuid4().hex[:6]}",
            amount=Decimal("1200"), settled_at=datetime(2027, 3, 27, tzinfo=UTC),
        )


def test_maker_checker_violation_denied(db, scenario):
    _ling, _ = scenario("AED")
    batch = create_batch(db, "2027-12", created_by=_finance_user(db).id)
    with pytest.raises(PermissionError):
        approve_batch(db, batch.id, approver=_finance_user(db).id)


def test_cross_currency_separate_obligations(db, scenario):
    """§8.5 row 13: different contract currencies -> separate totals, never mixed."""
    ling_aed, contract_aed = scenario("AED")
    ling_eur, contract_eur = scenario("EUR")
    _accrue(db, ling_aed, contract_aed, "2026-12", "1000")
    _accrue(db, ling_eur, contract_eur, "2026-12", "250")
    oblig_aed = _obligation(db, ling_aed, "2026-12")
    oblig_eur = _obligation(db, ling_eur, "2026-12")
    assert oblig_aed.currency == "AED" and oblig_eur.currency == "EUR"
    assert oblig_aed.id != oblig_eur.id
    assert Decimal(str(oblig_aed.amount)) == Decimal("1000")
    assert Decimal(str(oblig_eur.amount)) == Decimal("250")


def test_replacement_role_two_accruals_one_exam(db, scenario):
    """§8.5 row 12: replacement 100% + original 50% -> two accruals, one exam."""
    ling, contract = scenario("AED")
    e1 = post_accrual(
        db, assignment_id=None, contract=contract, rule_amount=Decimal("500"),
        amount_type="FIXED", base_amount=Decimal("0"), service_month="2026-12",
        entry_kind="ACCRUAL", idempotency_key=f"repl-primary:{uuid.uuid4().hex[:8]}",
    )
    e2 = post_accrual(
        db, assignment_id=None, contract=contract, rule_amount=Decimal("1000"),
        amount_type="FIXED", base_amount=Decimal("0"), service_month="2026-12",
        entry_kind="ACCRUAL", idempotency_key=f"repl-replace:{uuid.uuid4().hex[:8]}",
    )
    consolidate_obligation(db, ling.id, "2026-12")
    oblig = _obligation(db, ling, "2026-12")
    assert Decimal(str(oblig.amount)) == Decimal("1500")
    assert e1.id != e2.id


def test_duplicate_invoice_submission_single_obligation(db, scenario):
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-02", "1000")
    oblig = _obligation(db, ling, "2027-02")
    h = f"dup-{uuid.uuid4().hex[:8]}"
    inv1 = _submit(db, oblig, 1000, received_at=deadline_dt("2027-02") - _days(2), tag=h)
    inv2 = _submit(db, oblig, 1000, received_at=deadline_dt("2027-02") - _days(1), tag=h)
    assert inv1.id == inv2.id


def test_on_time_classification_cutoff_boundary(db, scenario):
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-01", "1000")
    oblig = _obligation(db, ling, "2027-01")
    deadline = deadline_dt("2027-01")
    inv = _submit(db, oblig, 1000, received_at=deadline - timedelta(seconds=1), tag="b1")
    assert inv.on_time is True


def _cycle_order(cycle: str) -> int:
    y, m = cycle.split("-")
    return int(y) * 12 + int(m)


def test_year_end_rollover_outstanding_persists(db, scenario):
    """§8.5 row 16: unpaid balance persists across the year boundary."""
    ling, contract = scenario("AED")
    _accrue(db, ling, contract, "2027-11", "1000")
    oblig = _obligation(db, ling, "2027-11")
    for cycle in ("2027-12", "2028-03", "2028-06"):
        run_cycle(db, cycle)
    assert Decimal(str(oblig.amount)) == Decimal("1000")
    assert _cycle_order(oblig.earliest_cycle) >= _cycle_order("2028-09")

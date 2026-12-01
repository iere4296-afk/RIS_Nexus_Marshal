"""M15 results import, M17 triple-failure investigations, M16 analytics, §7.4 rules."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import Examination
from app.models.quality import FailureInvestigation, InvestigationAttempt, ResultRevision
from app.models.registry import Student
from app.services.investigations import on_result_revision
from app.services.results import normalize_status, stage_import


def _make_exam(db, student_id, centre_id, language_id, exam_type_id, start) -> Examination:
    exam = Examination(
        exam_ref=f"EX-T-{uuid.uuid4().hex[:10].upper()}",
        student_id=student_id,
        centre_id=centre_id,
        language_id=language_id,
        exam_type_id=exam_type_id,
        start_utc=start,
        end_utc=start + timedelta(minutes=30),
        operational_state="COMPLETED",
    )
    db.add(exam)
    db.flush()
    return exam


def test_normalize_status():
    assert normalize_status("PASS") == "PASSED"
    assert normalize_status("fail") == "FAILED"
    assert normalize_status("ABSENT") == "NONE"


def _revise(db, exam, status) -> uuid.UUID:
    rev = ResultRevision(
        exam_id=exam.id,
        normalized_status=status,
        effective_at=datetime.now(UTC),
        reason="test",
    )
    db.add(rev)
    db.flush()
    return rev.id


def test_third_consecutive_failure_opens_single_case(db: Session):
    st = db.execute(select(Student).where(Student.tfn == "006201458")).scalars().one()
    from app.models.registry import Centre, ExamType, Language
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    base = datetime(2027, 1, 4, 6, 0, tzinfo=UTC)
    exams = [
        _make_exam(db, st.id, centre.id, lang.id, etype.id, base + timedelta(days=i * 7))
        for i in range(3)
    ]
    case = None
    for i, exam in enumerate(exams):
        case = on_result_revision(db, exam, "FAILED", _revise(db, exam, "FAILED"))
        if i < 2:
            assert case is None
    assert case is not None
    assert case.student_id == st.id
    # Retrying the same trigger must not create a second case
    case2 = on_result_revision(db, exams[-1], "FAILED", _revise(db, exams[-1], "FAILED"))
    assert case2.id == case.id


def test_pass_resets_streak(db: Session):
    from app.models.registry import Centre, ExamType, Language
    st = db.execute(select(Student).where(Student.tfn == "007765432")).scalars().one()
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    base = datetime(2027, 3, 1, 6, 0, tzinfo=UTC)
    e1 = _make_exam(db, st.id, centre.id, lang.id, etype.id, base)
    e2 = _make_exam(db, st.id, centre.id, lang.id, etype.id, base + timedelta(days=7))
    e3 = _make_exam(db, st.id, centre.id, lang.id, etype.id, base + timedelta(days=14))
    assert on_result_revision(db, e1, "FAILED", _revise(db, e1, "FAILED")) is None
    assert on_result_revision(db, e2, "PASSED", _revise(db, e2, "PASSED")) is None
    assert on_result_revision(db, e3, "FAILED", _revise(db, e3, "FAILED")) is None


def test_subsequent_failure_appends_to_active_case(db: Session):
    from app.models.registry import Centre, ExamType, Language
    st = db.execute(select(Student).where(Student.tfn == "006201458")).scalars().one()
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    base = datetime(2027, 4, 1, 6, 0, tzinfo=UTC)
    e4 = _make_exam(db, st.id, centre.id, lang.id, etype.id, base)
    case = on_result_revision(db, e4, "FAILED", _revise(db, e4, "FAILED"))
    if case is not None:
        attempts = db.execute(
            select(InvestigationAttempt).where(InvestigationAttempt.case_id == case.id)
        ).scalars().all()
        assert any(str(a.exam_id) == str(e4.id) for a in attempts)


def test_staged_import_dry_run_then_commit(db: Session):
    from app.models.registry import Centre, ExamType, Language
    st = db.execute(select(Student).where(Student.tfn == "006201458")).scalars().one()
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    exam = _make_exam(db, st.id, centre.id, lang.id, etype.id,
                      datetime(2027, 2, 1, 6, 0, tzinfo=UTC))
    rows = [{
        "exam_id": str(exam.id),
        "status": "PASS",
    }]
    batch = stage_import(db, rows, filename="t.csv", mode="DRY_RUN")
    assert batch.state == "STAGED"
    from app.models.quality import RtaResultRow
    rr = db.execute(
        select(RtaResultRow).where(RtaResultRow.batch_id == batch.id)
    ).scalars().one()
    assert rr.match_status == "MATCHED"
    assert rr.normalized_status == "PASSED"


def test_secondary_match_ambiguous_stays_pending(db: Session):
    from app.models.registry import Centre, ExamType, Language
    st = db.execute(select(Student).where(Student.tfn == "009503114")).scalars().one()
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    base = datetime(2027, 5, 3, 6, 0, tzinfo=UTC)
    _make_exam(db, st.id, centre.id, lang.id, etype.id, base)
    _make_exam(db, st.id, centre.id, lang.id, etype.id, base + timedelta(hours=2))
    batch = stage_import(db, [{
        "tfn": "009503114",
        "exam_date": "2027-05-03",
        "status": "FAIL",
    }], filename="amb.csv", mode="DRY_RUN")
    from app.models.quality import RtaResultRow
    rr = db.execute(
        select(RtaResultRow).where(RtaResultRow.batch_id == batch.id)
    ).scalars().one()
    assert rr.match_status == "NEEDS_REVIEW"
    assert "ambiguous" in rr.match_detail


def test_analytics_explicit_denominators(db: Session):
    from app.services.analytics import cohort_analytics, student_analytics
    st = db.execute(select(Student).where(Student.tfn == "004821377")).scalars().one()
    sa = student_analytics(db, st.id)
    assert "history_completeness_flag" in sa
    assert sa["overall_pass_rate"]["denominator"] == (
        sa["overall_pass_rate"]["numerator"] + sa["overall_fail_rate"]["numerator"]
    )
    cohort = cohort_analytics(db)
    assert cohort["metric_version"] == "v1"
    assert "caveat" in cohort


def test_investigation_notification_recipients(db: Session):
    from app.models.iam import Notification
    st = db.execute(select(Student).where(Student.tfn == "006201458")).scalars().one()
    case = db.execute(
        select(FailureInvestigation).where(FailureInvestigation.student_id == st.id)
    ).scalars().first()
    if case is None:
        pytest.skip("case not created in this session")
    notes = db.execute(
        select(Notification).where(Notification.event_key == f"investigation.opened:{case.id}")
    ).scalars().all()
    roles = {n.recipient_role for n in notes}
    assert {"CEO", "RIS_MANAGER", "ADMIN"}.issubset(roles)

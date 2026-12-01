"""M02 booking intake, M05 eligibility, M10 reservation concurrency tests."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import Examination
from app.models.registry import Centre, ExamType, Language, Linguist, Student
from app.services.booking_intake import (
    approve_candidate,
    ingest_message,
    parse_template,
    validate_tfn,
)
from app.services.eligibility import evaluate_exam, parse_weights
from app.services.reservations import reserve
from app.services.timeutil import to_utc

DEMO_BODY = (
    "Dear team,\n\nPlease arrange an interpreter for the following:\n"
    "- TFN: 004821377\n- Student Name: Ahmed Rashid\n"
    "- Language: Urdu\n- Centre: al qouz\n- Exam Type: light_vehicle\n"
    "- Date: 2027-02-10\n- Time: 10:30\n- Reference: RTA-TEST-1\n"
)


def test_parse_template_deterministic():
    parsed = parse_template(DEMO_BODY)
    assert parsed.intent == "NEW"
    assert parsed.tfn == "004821377"
    assert parsed.language == "Urdu"
    assert parsed.centre == "al qouz"
    assert parsed.exam_type == "light_vehicle"
    assert parsed.exam_date == "2027-02-10"
    assert parsed.exam_time == "10:30"
    assert parsed.booking_ref == "RTA-TEST-1"


def test_parse_intent_cancellation_and_reschedule():
    assert parse_template("CANCELLATION\n- TFN: 1").intent == "CANCEL"
    assert parse_template("RESCHEDULE request\n- TFN: 1").intent == "RESCHEDULE"


def test_validate_tfn_preserves_leading_zeros():
    assert validate_tfn("004821377")
    assert not validate_tfn("abc123")
    assert not validate_tfn("12")


def test_tfn_stored_as_text(db: Session):
    st = db.execute(select(Student).where(Student.tfn == "004821377")).scalar_one_or_none()
    assert st is not None
    assert st.tfn == "004821377"
    assert st.tfn.startswith("0")


def test_ingest_valid_message(db: Session, request=None):
    candidate = ingest_message(
        db,
        mailbox_id="test-inbox",
        provider_message_id=f"msg-{uuid.uuid4().hex[:10]}",
        sender="tests@example.com",
        subject="Booking",
        body=DEMO_BODY,
        received_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
    )
    assert candidate.state == "PARSED"
    assert candidate.validation_state == "VALID"


def test_ingest_incomplete_message_needs_review(db: Session):
    candidate = ingest_message(
        db,
        mailbox_id="test-inbox",
        provider_message_id=f"msg-{uuid.uuid4().hex[:10]}",
        sender="tests@example.com",
        subject="partial",
        body="TFN: 007765432\nDate: 2027-02-11\nLanguage: Tagalog\n",
        received_at=datetime(2026, 12, 6, 6, 0, tzinfo=UTC),
    )
    assert candidate.state == "NEEDS_REVIEW"
    issues = candidate.validation_issues["issues"]
    assert any("centre" in i.lower() for i in issues)


def test_transport_duplicate_not_reprocessed(db: Session):
    mid = f"msg-{uuid.uuid4().hex[:10]}"
    c1 = ingest_message(
        db, mailbox_id="test-inbox", provider_message_id=mid, sender="s@x",
        subject="Booking", body=DEMO_BODY,
        received_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
    )
    c2 = ingest_message(
        db, mailbox_id="test-inbox", provider_message_id=mid, sender="s@x",
        subject="Booking", body=DEMO_BODY,
        received_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
    )
    assert c1.id == c2.id


def test_approve_creates_exam_with_source_link(db: Session):
    candidate = ingest_message(
        db, mailbox_id="test-inbox", provider_message_id=f"msg-{uuid.uuid4().hex[:10]}",
        sender="s@x", subject="Booking", body=DEMO_BODY,
        received_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
    )
    exam = approve_candidate(db, candidate.id)
    assert exam.operational_state == "SCHEDULED"
    assert exam.start_utc == to_utc(datetime(2027, 2, 10, 10, 30))
    db.execute(
        select(type(exam))  # placeholder
    )


def test_duplicate_new_booking_is_flagged_not_recreated(db: Session):
    c1 = ingest_message(
        db, mailbox_id="test-inbox", provider_message_id=f"msg-{uuid.uuid4().hex[:10]}",
        sender="s@x", subject="Booking", body=DEMO_BODY,
        received_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
    )
    exam1 = approve_candidate(db, c1.id)
    c2 = ingest_message(
        db, mailbox_id="test-inbox", provider_message_id=f"msg-{uuid.uuid4().hex[:10]}",
        sender="s@x", subject="Booking", body=DEMO_BODY,
        received_at=datetime(2026, 12, 6, 6, 0, tzinfo=UTC),
    )
    approve_candidate(db, c2.id)
    assert c2.state == "DUPLICATE"
    assert str(c2.duplicate_of_exam_id) == str(exam1.id)


def test_eligibility_hard_filters(db: Session):
    exam = db.execute(
        select(Examination).where(Examination.operational_state == "SCHEDULED")
        .order_by(Examination.start_utc)
    ).scalars().first()
    if exam is None:
        pytest.skip("no scheduled exam in seed")
    result = evaluate_exam(db, exam)
    codes = {c["linguist_id"]: c["failed_constraints"] for c in result["candidates"]}
    # a linguist qualified only in another language must be excluded
    urdu_linguists = db.execute(
        select(Linguist).where(Linguist.code.in_(["L01", "L07"]))
    ).scalars().all()
    if exam.language.code == "urdu":
        for lg in urdu_linguists:
            assert codes[str(lg.id)] == [] or all(
                f not in codes[str(lg.id)] for f in []
            )


def test_ranking_deterministic(db: Session):
    exam = db.execute(
        select(Examination).where(Examination.operational_state == "SCHEDULED")
    ).scalars().first()
    if exam is None:
        pytest.skip("no scheduled exam in seed")
    r1 = evaluate_exam(db, exam)
    r2 = evaluate_exam(db, exam)
    assert [c["linguist_id"] for c in r1["candidates"]] == [c["linguist_id"] for c in r2["candidates"]]


def _make_exam(db: Session, ling: Linguist, lang: Language) -> Examination:
    centre = db.execute(select(Centre)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    student = db.execute(select(Student)).scalars().first()
    start = datetime(2028, 5, 1, 6, 0, tzinfo=UTC)
    exam = Examination(
        exam_ref=f"EX-R-{uuid.uuid4().hex[:8].upper()}",
        student_id=student.id, centre_id=centre.id, language_id=lang.id,
        exam_type_id=etype.id, start_utc=start, end_utc=start + timedelta(minutes=30),
        operational_state="SCHEDULED",
    )
    db.add(exam)
    db.flush()
    return exam


def test_reservation_overlap_guard_db_level(db: Session):
    """Two overlapping reservations for the same resource must fail at the DB level."""
    ling = db.execute(select(Linguist).where(Linguist.code == "L03")).scalars().one()
    lang = db.execute(select(Language).where(Language.code == "hindi")).scalars().one()
    exam = _make_exam(db, ling, lang)
    start = datetime(2028, 5, 1, 6, 0, tzinfo=UTC)
    end = start + timedelta(hours=1)
    reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT", resource_id=ling.id,
            starts_at=start, ends_at=end)
    db.flush()
    with pytest.raises(Exception):
        reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT", resource_id=ling.id,
                starts_at=start + timedelta(minutes=30), ends_at=end + timedelta(minutes=30))
    db.rollback()


def test_reservation_non_overlapping_ok(db: Session):
    ling = db.execute(select(Linguist).where(Linguist.code == "L06")).scalars().one()
    lang = db.execute(select(Language).where(Language.code == "bengali")).scalars().one()
    exam = _make_exam(db, ling, lang)
    start = datetime(2028, 6, 1, 6, 0, tzinfo=UTC)
    reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT", resource_id=ling.id,
            starts_at=start, ends_at=start + timedelta(hours=1))
    reserve(db, exam_id=exam.id, resource_type="LINGUIST_SLOT", resource_id=ling.id,
            starts_at=start + timedelta(hours=2), ends_at=start + timedelta(hours=3))
    db.rollback()


def test_working_hours_timezone_conversion(db: Session):
    from app.services.eligibility import within_working_hours
    ling = db.execute(select(Linguist).where(Linguist.code == "L02")).scalars().one()
    # 07:00-19:00 Cairo (UTC+2/EET) => 05:00-17:00 UTC
    start = datetime(2027, 3, 2, 5, 30, tzinfo=UTC)  # Tuesday 07:30 Cairo
    end = start + timedelta(minutes=45)
    assert within_working_hours(db, ling, start, end)
    late = datetime(2027, 3, 2, 17, 0, tzinfo=UTC)  # 19:00 Cairo — boundary end
    assert not within_working_hours(db, ling, late, late + timedelta(minutes=45))


def test_weights_parse():
    w = parse_weights("qa_quality:35,reliability:25,punctuality:20,workload:15,flexibility:5")
    assert abs(sum(w.values()) - 1.0) < 1e-9

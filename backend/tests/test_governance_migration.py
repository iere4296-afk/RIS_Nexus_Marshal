"""M30 historical migration + M32 data governance & retention."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import Examination, ExamSourceLink
from app.models.quality import Recording
from app.models.registry import Centre, ExamType, Language
from app.services.governance import (
    create_policy,
    evaluate_retention,
    place_legal_hold,
    release_legal_hold,
)
from app.services.migration import commit, dry_run


def _ids(db: Session) -> dict[str, str]:
    centre = db.execute(select(Centre)).scalars().first()
    lang = db.execute(select(Language)).scalars().first()
    etype = db.execute(select(ExamType)).scalars().first()
    return {"centre_id": str(centre.id), "language_id": str(lang.id),
            "exam_type_id": str(etype.id)}


def _row(db: Session, tfn="009001001", date="2026-06-15", ref="REF-001", **over):
    row = {"tfn": tfn, "name": "Migrated Person", "date": date, "time": "10:00",
           "outcome": "PASSED", "ref": ref, **_ids(db)}
    row.update(over)
    return row


def test_dry_run_flags_invalid_rows(db: Session):
    result = dry_run(db, [
        _row(db),
        _row(db, tfn="abc", ref="REF-002"),
        _row(db, ref="REF-003", centre_id=str(uuid.uuid4())),
        _row(db, ref="REF-004", date=""),
    ])
    assert result["rows"] == 4
    assert result["issues"] == 3
    assert result["status"] == "STAGED"


def test_dry_run_is_idempotent_on_content(db: Session):
    rows = [_row(db, ref="REF-IDEM-1"), _row(db, tfn="009001002", ref="REF-IDEM-2")]
    first = dry_run(db, rows)
    second = dry_run(db, rows)
    assert second["idempotent"] is True
    assert second["batch_id"] == first["batch_id"]


def test_duplicate_ref_within_batch_and_against_history(db: Session):
    first = dry_run(db, [_row(db, ref="REF-DUP")])
    commit(db, uuid.UUID(first["batch_id"]))
    rerun = dry_run(db, [
        _row(db, ref="REF-DUP", tfn="009001003"),
        _row(db, ref="REF-DUP", tfn="009001004"),
    ])
    assert rerun["issues"] == 2
    rows = db.execute(
        select(ExamSourceLink).where(ExamSourceLink.external_booking_ref == "REF-DUP")
    ).scalars().all()
    assert len(rows) == 1


def test_commit_creates_exams_and_skips_review_rows(db: Session):
    result = dry_run(db, [_row(db, ref="REF-COMMIT-1"),
                          _row(db, ref="REF-COMMIT-2", date="bad")])
    out = commit(db, uuid.UUID(result["batch_id"]))
    assert out["committed"] == 1
    assert out["skipped"] == 1
    link = db.execute(
        select(ExamSourceLink).where(ExamSourceLink.external_booking_ref == "REF-COMMIT-1")
    ).scalars().one()
    exam = db.get(Examination, link.exam_id)
    assert exam.operational_state == "COMPLETED"
    assert exam.official_outcome == "PASSED"
    assert exam.exam_ref.startswith("EX-MIG-")


def test_commit_refused_when_all_rows_need_review(db: Session):
    result = dry_run(db, [_row(db, tfn="", ref="REF-ALLBAD")])
    try:
        commit(db, uuid.UUID(result["batch_id"]))
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_commit_is_not_repeatable(db: Session):
    result = dry_run(db, [_row(db, ref="REF-ONCE")])
    bid = uuid.UUID(result["batch_id"])
    commit(db, bid)
    try:
        commit(db, bid)
        raised = False
    except ValueError:
        raised = True
    assert raised


# ---- M32 governance ----


def _recording(db: Session, detected_at: datetime, drive: str) -> Recording:
    rec = Recording(drive_id=drive, item_id=f"item-{drive}", name=f"rec-{drive}",
                    detected_at=detected_at)
    db.add(rec)
    db.flush()
    return rec


def test_retention_policy_versioning_and_validation(db: Session):
    p1 = create_policy(db, "RECORDINGS", 365, "DPA-2026")
    p2 = create_policy(db, "RECORDINGS", 180, "DPA-2027")
    assert p2.version == p1.version + 1
    try:
        create_policy(db, "STUDENTS", 30)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_retention_flags_old_only_and_respects_legal_hold(db: Session):
    create_policy(db, "RECORDINGS", 90)
    now = datetime.now(UTC)
    old = _recording(db, now - timedelta(days=120), "DRV-OLD")
    fresh = _recording(db, now - timedelta(days=10), "DRV-NEW")
    held = _recording(db, now - timedelta(days=200), "DRV-HELD")
    place_legal_hold(db, "recording", str(held.id), "court case")

    result = evaluate_retention(db, now=now)
    stats = result["classes"]["RECORDINGS"]
    db.refresh(old)
    db.refresh(fresh)
    db.refresh(held)
    assert stats["flagged_expire_eligible"] == 1
    assert old.retention_state == "EXPIRE_ELIGIBLE"
    assert fresh.retention_state == "KEEP"
    assert held.retention_state == "KEEP"
    assert "No records deleted" in result["note"]


def test_legal_hold_release_unblocks_flagging(db: Session):
    create_policy(db, "RECORDINGS", 30)
    now = datetime.now(UTC)
    rec = _recording(db, now - timedelta(days=400), "DRV-REL")
    hold = place_legal_hold(db, "recording", str(rec.id), "investigation")

    evaluate_retention(db, now=now)
    db.refresh(rec)
    assert rec.retention_state == "KEEP"

    release_legal_hold(db, hold.id)
    evaluate_retention(db, now=now)
    db.refresh(rec)
    assert rec.retention_state == "EXPIRE_ELIGIBLE"
    db.refresh(hold)
    assert hold.state == "RELEASED"

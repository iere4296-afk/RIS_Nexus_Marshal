"""Recordings (M12), multilingual speech processing (M13) and QA checklist (M14)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import Notification
from app.models.ops import Examination
from app.models.quality import (
    ExamRecordingLink,
    QaAssessment,
    QaChecklist,
    QaChecklistItem,
    QaFinding,
    QaReview,
    Recording,
    TranscriptionJob,
    TranscriptSegment,
)
from app.services.notifications import notify_roles


def index_mock_recording(
    db: Session,
    *,
    drive_id: str,
    item_id: str,
    name: str,
    owner_ref: str = "",
    duration_seconds: int = 0,
    actor_request=None,
) -> Recording:
    rec = db.execute(
        select(Recording).where(Recording.drive_id == drive_id, Recording.item_id == item_id)
    ).scalar_one_or_none()
    if rec:
        return rec
    rec = Recording(
        drive_id=drive_id,
        item_id=item_id,
        name=name,
        owner_ref=owner_ref,
        duration_seconds=duration_seconds,
        status="DETECTED",
        match_state="MATCH_REVIEW",
        detected_at=datetime.now(UTC),
    )
    db.add(rec)
    db.flush()
    return rec


def match_recording_to_exam(
    db: Session,
    recording_id: uuid.UUID,
    exam_id: uuid.UUID,
    match_method: str = "MANUAL",
    verified_by: uuid.UUID | None = None,
    actor_request=None,
) -> ExamRecordingLink:
    link = db.execute(
        select(ExamRecordingLink).where(
            ExamRecordingLink.exam_id == exam_id,
            ExamRecordingLink.recording_id == recording_id,
        )
    ).scalar_one_or_none()
    if link:
        return link
    link = ExamRecordingLink(
        exam_id=exam_id,
        recording_id=recording_id,
        match_method=match_method,
        verified_by=verified_by,
        match_state="MATCHED" if verified_by else "MATCH_REVIEW",
    )
    db.add(link)
    rec = db.get(Recording, recording_id)
    rec.status = "MATCHED"
    rec.match_state = "MATCHED" if verified_by else "MATCH_REVIEW"
    db.flush()
    audit(db, actor_request, "recording.matched", "exam_recording_link", link.id,
          {"exam_id": str(exam_id), "method": match_method})
    return link


def detect_missing_recordings(db: Session, grace_hours: int = 6) -> int:
    """Completed exams without a matched recording generate a MISSING alert once."""
    cutoff = datetime.now(UTC)
    completed = db.execute(
        select(Examination).where(Examination.operational_state == "COMPLETED")
    ).scalars().all()
    alerted = 0
    for exam in completed:
        if exam.end_utc and (cutoff - exam.end_utc).total_seconds() < grace_hours * 3600:
            continue
        link = db.execute(
            select(ExamRecordingLink).where(ExamRecordingLink.exam_id == exam.id)
        ).scalars().first()
        if link:
            continue
        event_key = f"recording.missing:{exam.id}"
        exists = db.execute(
            select(Notification.id).where(Notification.event_key == event_key)
        ).scalar_one_or_none()
        if exists:
            continue
        notified = notify_roles(
            db,
            event_key=event_key,
            roles=["RIS_MANAGER", "OPERATOR"],
            subject=f"Missing recording for {exam.exam_ref}",
            body="A completed exam has no matched recording. Open a recovery task; "
                 "QA and investigations require this evidence.",
            template_code="RECORDING_MISSING",
        )
        alerted += notified
    db.flush()
    return alerted


def run_mock_transcription(db: Session, recording_id: uuid.UUID, language: str,
                           actor_request=None) -> TranscriptionJob:
    from app.integrations.mock_adapters import mock_transcribe
    rec = db.get(Recording, recording_id)
    if rec is None:
        raise ValueError("recording not found")
    job = TranscriptionJob(
        recording_id=recording_id,
        config_hash="mock-config-v1",
        state="RUNNING",
        provider="mock",
    )
    db.add(job)
    db.flush()
    result = mock_transcribe(rec.item_id, language)
    for seg in result["segments"]:
        db.add(TranscriptSegment(
            transcript_id=job.id,
            speaker_label=seg["speaker"],
            start_ms=seg["start_ms"],
            end_ms=seg["end_ms"],
            original_text=seg["original"],
            translation=seg["translation"],
        ))
    job.state = "SUCCEEDED"
    db.flush()
    return job


def run_mock_assessment(
    db: Session,
    exam_id: uuid.UUID,
    checklist_id: uuid.UUID,
    recording_id: uuid.UUID | None,
    actor_request=None,
) -> QaAssessment:
    from app.integrations.mock_adapters import mock_checklist_findings
    job = db.execute(
        select(TranscriptionJob).where(TranscriptionJob.recording_id == recording_id)
        .order_by(TranscriptionJob.created_at.desc())
    ).scalars().first()
    if job is None and recording_id is not None:
        exam = db.get(Examination, exam_id)
        lang_code = "unknown"
        from app.models.registry import Language
        lang = db.get(Language, exam.language_id)
        lang_code = lang.code if lang else lang_code
        job = run_mock_transcription(db, recording_id, lang_code, actor_request)

    assessment = QaAssessment(
        exam_id=exam_id,
        recording_id=recording_id,
        checklist_id=checklist_id,
        model="mock-proc-v1",
        review_state="PROVISIONAL",
        certainty_labels={
            "disclaimer": "Provisional AI output. Labels: OBSERVED / POSSIBLE / UNCERTAIN / "
                          "UNAVAILABLE. Never asserts an unrecorded root cause.",
        },
    )
    db.add(assessment)
    db.flush()

    items = db.execute(
        select(QaChecklistItem).where(QaChecklistItem.checklist_id == checklist_id)
        .order_by(QaChecklistItem.position)
    ).scalars().all()
    findings = mock_checklist_findings([])
    by_code = {f["item_code"]: f for f in findings}
    score_sum, score_count = 0.0, 0
    for item in items:
        f = by_code.get(item.code)
        if f is None:
            db.add(QaFinding(
                assessment_id=assessment.id,
                item_id=item.id,
                status="NOT_ASSESSED",
                certainty="UNAVAILABLE",
                note="No evidence available for this item in the synthetic pipeline.",
            ))
            continue
        db.add(QaFinding(
            assessment_id=assessment.id,
            item_id=item.id,
            status=f["status"],
            certainty=f["certainty"],
            start_ms=f["evidence_ms"][0] if f["evidence_ms"] else None,
            end_ms=f["evidence_ms"][1] if f["evidence_ms"] else None,
            note=f["note"],
        ))
        if f["status"] == "PASS":
            score_sum += 1
        score_count += 1
    if score_count:
        assessment.provisional_score = round(100.0 * score_sum / score_count, 2)
    db.flush()
    return assessment


def verify_assessment(
    db: Session,
    assessment_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    decision: str,
    verified_score: float | None,
    reason: str = "",
    actor_request=None,
) -> QaAssessment:
    assessment = db.get(QaAssessment, assessment_id)
    if assessment is None:
        raise ValueError("assessment not found")
    db.add(QaReview(
        assessment_id=assessment_id,
        reviewer_id=reviewer_id,
        decision=decision,
        verified_score=verified_score,
        reason=reason,
    ))
    assessment.review_state = "VERIFIED" if decision == "APPROVE" else "REVIEW_REQUIRED"
    if verified_score is not None:
        assessment.provisional_score = verified_score
    db.flush()
    audit(db, actor_request, "qa.review_recorded", "qa_assessment", assessment.id,
          {"decision": decision})
    return assessment


def publish_checklist(db: Session, checklist_id: uuid.UUID, effective_at: datetime | None = None,
                      actor_request=None) -> QaChecklist:
    checklist = db.get(QaChecklist, checklist_id)
    if checklist is None:
        raise ValueError("checklist not found")
    checklist.status = "PUBLISHED"
    checklist.effective_at = effective_at or datetime.now(UTC)
    db.flush()
    audit(db, actor_request, "qa.checklist_published", "qa_checklist", checklist.id,
          {"version": checklist.version})
    return checklist


def seed_default_checklist(db: Session) -> QaChecklist:
    existing = db.execute(
        select(QaChecklist).where(QaChecklist.code == "PROCEDURE", QaChecklist.version == 1)
    ).scalar_one_or_none()
    if existing:
        return existing
    cl = QaChecklist(code="PROCEDURE", version=1, status="DRAFT")
    db.add(cl)
    db.flush()
    items = [
        ("GREETING", "Interpreter greeted the student and introduced their role.", "MAJOR"),
        ("COMPLETE_TRANSLATION", "Every exam question was translated completely.", "CRITICAL"),
        ("NO_COACHING", "No coaching, hinting or answering on behalf of the student.", "CRITICAL"),
        ("NEUTRAL_TONE", "Neutral professional tone; no editorialising.", "MINOR"),
        ("PRIVACY", "No personal data discussed beyond exam content.", "MAJOR"),
    ]
    for pos, (code, req, sev) in enumerate(items):
        db.add(QaChecklistItem(
            checklist_id=cl.id, code=code, requirement=req, severity=sev, position=pos,
            guidance="Assess only what is observable in the transcript; label uncertainty.",
        ))
    db.flush()
    return cl

"""Booking intake (M02): deterministic template parsing, validation, dedupe, exam creation.

Implements blueprint §7.2. An LLM structured-extraction fallback is available behind a
mock adapter and is advisory only; state changes always happen through this service.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.models.iam import OutboxEvent
from app.models.ops import (
    BookingCandidate,
    BookingMessage,
    Examination,
    ExamSourceLink,
)
from app.models.registry import Centre, CentreAlias, ExamType, Language, LanguageAlias, Student
from app.services.timeutil import dubai_tz, to_utc

TEMPLATED_LINE = re.compile(r"^\s*[-•*]?\s*(?P<label>[A-Za-z /_()]+?)\s*:\s*(?P<value>.+?)\s*$")


@dataclass
class ParsedBooking:
    intent: str = "NEW"
    tfn: str = ""
    student_name: str = ""
    language: str = ""
    centre: str = ""
    exam_type: str = ""
    exam_date: str = ""  # ISO date
    exam_time: str = ""  # HH:MM
    booking_ref: str = ""
    notes: str = ""
    issues: list[str] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        required = [self.tfn, self.language, self.centre, self.exam_type, self.exam_date, self.exam_time]
        ok = sum(1 for v in required if v)
        return round(ok / len(required), 3)


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().lower()


def parse_template(body: str) -> ParsedBooking:
    parsed = ParsedBooking()
    current_heading = ""
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.lower().startswith("subject:"):
            line = line[len("subject:"):].strip()
        if line.upper().startswith("CANCELLATION") or line.upper().startswith("CANCEL"):
            parsed.intent = "CANCEL"
        elif line.upper().startswith("RESCHEDUL"):
            parsed.intent = "RESCHEDULE"
        m = TEMPLATED_LINE.match(line)
        if not m:
            current_heading = line.upper()
            continue
        label, value = m.group("label").strip().lower(), m.group("value").strip()
        if "tfn" in label or "traffic file" in label:
            parsed.tfn = value
        elif "student" in label and "name" in label:
            parsed.student_name = value
        elif "language" in label or ("language" in current_heading and not parsed.language):
            parsed.language = value
        elif "centre" in label or "location" in label:
            parsed.centre = value
        elif "exam" in label and "type" in label:
            parsed.exam_type = value
        elif "date" in label:
            parsed.exam_date = value
        elif "time" in label:
            parsed.exam_time = value
        elif "reference" in label or "ref" in label:
            parsed.booking_ref = value
        elif "note" in label:
            parsed.notes = value
    return parsed


def validate_tfn(tfn: str) -> bool:
    """Validate TFN as text: digits, preserve leading zeros, reasonable length."""
    return bool(re.fullmatch(r"\d{6,15}", tfn or ""))


def validate_iso_date(value: str) -> bool:
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def _resolve_language(db: Session, text_value: str) -> Language | None:
    lang = db.execute(
        select(Language).where(Language.code == normalize(text_value))
    ).scalar_one_or_none()
    if lang:
        return lang
    alias_id = db.execute(
        select(LanguageAlias.language_id).where(LanguageAlias.normalized_alias == normalize(text_value))
    ).scalar_one_or_none()
    return db.get(Language, alias_id) if alias_id else None


def _resolve_centre(db: Session, text_value: str) -> Centre | None:
    centre = db.execute(
        select(Centre).where(Centre.code == normalize(text_value))
    ).scalar_one_or_none()
    if centre:
        return centre
    alias_id = db.execute(
        select(CentreAlias.centre_id).where(CentreAlias.normalized_alias == normalize(text_value))
    ).scalar_one_or_none()
    return db.get(Centre, alias_id) if alias_id else None


def _resolve_exam_type(db: Session, text_value: str) -> ExamType | None:
    return db.execute(
        select(ExamType).where(ExamType.code == normalize(text_value))
    ).scalar_one_or_none()


def validate_candidate(db: Session, parsed: ParsedBooking) -> tuple[str, list[str]]:
    issues: list[str] = []
    if parsed.tfn and not validate_tfn(parsed.tfn):
        issues.append(f"TFN '{parsed.tfn}' is not a valid digit string")
    if not parsed.tfn:
        issues.append("TFN missing")
    if not validate_iso_date(parsed.exam_date):
        issues.append("Exam date missing or not ISO YYYY-MM-DD")
    if not re.fullmatch(r"\d{1,2}:\d{2}", parsed.exam_time or ""):
        issues.append("Exam time missing or not HH:MM")
    if not parsed.centre:
        issues.append("Centre missing")
    if parsed.language and _resolve_language(db, parsed.language) is None:
        issues.append(f"Unknown language '{parsed.language}'")
    if parsed.centre and _resolve_centre(db, parsed.centre) is None:
        issues.append(f"Unknown centre '{parsed.centre}'")
    if parsed.exam_type and _resolve_exam_type(db, parsed.exam_type) is None:
        issues.append(f"Unknown exam type '{parsed.exam_type}'")
    state = "VALID" if not issues else "NEEDS_REVIEW"
    return state, issues


def compute_source_hash(body: str, received_at: datetime) -> str:
    return hashlib.sha256(f"{body}|{received_at.isoformat()}".encode()).hexdigest()


def find_transport_duplicate(db: Session, mailbox_id: str, provider_message_id: str) -> BookingMessage | None:
    return db.execute(
        select(BookingMessage).where(
            BookingMessage.mailbox_id == mailbox_id,
            BookingMessage.provider_message_id == provider_message_id,
        )
    ).scalar_one_or_none()


def find_legitimate_match(db: Session, parsed: ParsedBooking) -> Examination | None:
    """Match to an existing exam using RTA ref if present, else TFN+date+centre (never TFN alone)."""
    if parsed.booking_ref:
        link_exam = db.execute(
            select(ExamSourceLink).where(ExamSourceLink.external_booking_ref == parsed.booking_ref)
        ).scalar_one_or_none()
        if link_exam:
            return db.get(Examination, link_exam.exam_id)
    lang = _resolve_language(db, parsed.language)
    centre = _resolve_centre(db, parsed.centre)
    if not (parsed.tfn and parsed.exam_date and lang and centre):
        return None
    student = db.execute(
        select(Student).where(Student.authority == "RTA", Student.tfn == parsed.tfn)
    ).scalar_one_or_none()
    if not student:
        return None
    day_start = to_utc(datetime.strptime(parsed.exam_date, "%Y-%m-%d"))
    day_end = day_start + timedelta(days=1)
    return db.execute(
        select(Examination)
        .where(
            Examination.student_id == student.id,
            Examination.language_id == lang.id,
            Examination.centre_id == centre.id,
            Examination.start_utc >= day_start,
            Examination.start_utc < day_end,
            Examination.operational_state.notin_(["CANCELLED", "RESCHEDULED"]),
        )
        .order_by(Examination.start_utc)
    ).scalars().first()


def ingest_message(
    db: Session,
    *,
    mailbox_id: str,
    provider_message_id: str,
    sender: str,
    subject: str,
    body: str,
    received_at: datetime,
    provider_received_at: datetime | None = None,
    actor_request=None,
) -> BookingCandidate:
    """Step 1-5 of §7.2: authenticate+store immutable message, parse, validate, stage."""
    dup = find_transport_duplicate(db, mailbox_id, provider_message_id)
    if dup:
        existing_candidate = db.execute(
            select(BookingCandidate).where(BookingCandidate.message_id == dup.id)
        ).scalars().first()
        if existing_candidate:
            return existing_candidate

    msg = BookingMessage(
        mailbox_id=mailbox_id,
        provider_message_id=provider_message_id,
        source_hash=compute_source_hash(body, received_at),
        sender=sender,
        subject=subject,
        body_text=body,
        received_at=received_at,
        provider_received_at=provider_received_at or received_at,
    )
    db.add(msg)
    db.flush()

    parsed = parse_template(body or subject)
    state, issues = validate_candidate(db, parsed)
    candidate = BookingCandidate(
        message_id=msg.id,
        intent=parsed.intent,
        extracted={
            "tfn": parsed.tfn,
            "student_name": parsed.student_name,
            "language": parsed.language,
            "centre": parsed.centre,
            "exam_type": parsed.exam_type,
            "exam_date": parsed.exam_date,
            "exam_time": parsed.exam_time,
            "booking_ref": parsed.booking_ref,
            "notes": parsed.notes,
        },
        parse_method="TEMPLATE",
        confidence=parsed.confidence,
        validation_state=state,
        validation_issues={"issues": issues},
        state="PARSED" if state == "VALID" else "NEEDS_REVIEW",
    )
    db.add(candidate)
    db.flush()
    audit(db, actor_request, "booking.ingested", "booking_candidate", candidate.id,
          {"intent": parsed.intent, "validation_state": state, "issues": issues})
    db.add(OutboxEvent(
        event_type="booking.candidate_created",
        entity_type="booking_candidate",
        entity_id=str(candidate.id),
        dedupe_key=f"booking.candidate_created:{candidate.id}",
        payload={"candidate_id": str(candidate.id)},
    ))
    return candidate


def approve_candidate(
    db: Session,
    candidate_id: uuid.UUID,
    actor_request=None,
    force_new: bool = False,
) -> Examination | None:
    """Steps 6-11 of §7.2: create/update candidate+exam atomically with source linkage."""
    candidate = db.get(BookingCandidate, candidate_id)
    if candidate is None:
        raise ValueError("candidate not found") from None
    if candidate.state not in ("PARSED", "NEEDS_REVIEW"):
        raise ValueError(f"candidate in state {candidate.state}; only PARSED/NEEDS_REVIEW approvable") from None
    msg = db.get(BookingMessage, candidate.message_id)
    x = candidate.extracted
    parsed = ParsedBooking(
        intent=candidate.intent,
        tfn=x.get("tfn", ""),
        student_name=x.get("student_name", ""),
        language=x.get("language", ""),
        centre=x.get("centre", ""),
        exam_type=x.get("exam_type", ""),
        exam_date=x.get("exam_date", ""),
        exam_time=x.get("exam_time", ""),
        booking_ref=x.get("booking_ref", ""),
        notes=x.get("notes", ""),
    )
    state, issues = validate_candidate(db, parsed)
    if state != "VALID" and not force_new:
        candidate.state = "NEEDS_REVIEW"
        candidate.validation_issues = {"issues": issues}
        raise ValueError("candidate still invalid: " + "; ".join(issues)) from None

    if candidate.intent == "CANCEL":
        exam = find_legitimate_match(db, parsed)
        if exam is None:
            candidate.state = "NEEDS_REVIEW"
            raise ValueError("cancel could not be matched to an authoritative exam") from None
        if exam.operational_state in ("COMPLETED", "LIVE"):
            candidate.state = "NEEDS_REVIEW"
            raise ValueError("cannot cancel an exam already live/completed") from None
        exam.operational_state = "CANCELLED"
        candidate.state = "APPROVED"
        db.add(ExamSourceLink(
            exam_id=exam.id, message_id=msg.id,
            external_booking_ref=parsed.booking_ref, source_revision=2,
        ))
        audit(db, actor_request, "exam.cancelled", "examination", exam.id, {"from": "booking"})
        return exam

    duplicate = None if force_new else find_legitimate_match(db, parsed)
    if duplicate and parsed.intent == "NEW":
        candidate.state = "DUPLICATE"
        candidate.duplicate_of_exam_id = duplicate.id
        audit(db, actor_request, "booking.duplicate", "booking_candidate", candidate.id,
              {"exam_id": str(duplicate.id)})
        return duplicate

    lang = _resolve_language(db, parsed.language)
    centre = _resolve_centre(db, parsed.centre)
    exam_type = _resolve_exam_type(db, parsed.exam_type)
    student = db.execute(
        select(Student).where(Student.authority == "RTA", Student.tfn == parsed.tfn)
    ).scalar_one_or_none()
    if student is None:
        student = Student(tfn=parsed.tfn, name=parsed.student_name or f"TFN {parsed.tfn}")
        db.add(student)
        db.flush()
    elif parsed.student_name and not student.name:
        student.name = parsed.student_name

    start_local = datetime.strptime(f"{parsed.exam_date} {parsed.exam_time}", "%Y-%m-%d %H:%M")
    start_utc = to_utc(start_local.replace(tzinfo=dubai_tz()))
    duration = exam_type.default_duration_minutes if exam_type else 30
    end_utc = start_utc + timedelta(minutes=duration)

    exam = Examination(
        exam_ref=f"EX-{parsed.exam_date.replace('-', '')}-{uuid.uuid4().hex[:8].upper()}",
        student_id=student.id,
        centre_id=centre.id,
        language_id=lang.id,
        exam_type_id=exam_type.id,
        start_utc=start_utc,
        end_utc=end_utc,
        operational_state="SCHEDULED",
    )
    db.add(exam)
    db.flush()
    db.add(ExamSourceLink(
        exam_id=exam.id, message_id=msg.id,
        external_booking_ref=parsed.booking_ref, source_revision=1,
    ))
    candidate.state = "APPROVED"
    audit(db, actor_request, "exam.created_from_booking", "examination", exam.id,
          {"candidate_id": str(candidate.id), "start_utc": start_utc.isoformat()})
    return exam

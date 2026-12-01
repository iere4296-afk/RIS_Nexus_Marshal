"""Provider-neutral mock adapters (M11/M12/M13/M19). Live calls are gated behind
`provider_connections.enabled` + explicit settings; nothing here contacts a real API.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime


class MockAdapterError(Exception):
    pass


@dataclass
class MockOutlookMessage:
    provider_message_id: str
    sender: str
    subject: str
    body: str
    received_at: datetime


DEMO_INBOX_TEMPLATES = [
    {
        "provider_message_id": "AAQkAGM2-demo-0001",
        "sender": "bookings@alqouz-driving.ae",
        "subject": "Exam Booking - Al Qouz Centre",
        "body": (
            "Dear team,\n\nPlease arrange an interpreter for the following:\n"
            "- TFN: 004821377\n- Student Name: Ahmed Rashid\n"
            "- Language: Urdu\n- Centre: al qouz\n- Exam Type: light_vehicle\n"
            "- Date: 2026-12-08\n- Time: 10:30\n- Reference: RTA-2026-88123\n"
        ),
    },
    {
        "provider_message_id": "AAQkAGM2-demo-0002",
        "sender": "tests@deira.driving",
        "subject": "Interpreter required",
        "body": (
            "Hello,\n"
            "TFN: 005117902\nStudent Name: Fatima Noor\nLanguage: Arabic\n"
            "Centre: deira\nExam Type: motorcycle\nDate: 2026-12-08\nTime: 12:00\n"
        ),
    },
    {
        "provider_message_id": "AAQkAGM2-demo-0003",
        "sender": "bookings@alqouz-driving.ae",
        "subject": "CANCELLATION - RTA-2026-88123",
        "body": (
            "Please CANCEL the following:\n"
            "- TFN: 004821377\n- Language: Urdu\n- Centre: al qouz\n"
            "- Exam Type: light_vehicle\n- Date: 2026-12-08\n- Time: 10:30\n"
            "- Reference: RTA-2026-88123\n"
        ),
    },
    {
        "provider_message_id": "AAQkAGM2-demo-0004",
        "sender": "ops@burj-centre.ae",
        "subject": "RESCHEDULing request",
        "body": (
            "RESCHEDULE to a new date:\n"
            "- TFN: 009503114\n- Student Name: Priya Kumar\n- Language: Hindi\n"
            "- Centre: bur_dubai\n- Exam Type: heavy_truck\n- Date: 2026-12-09\n"
            "- Time: 09:00\n- Reference: RTA-2026-90117\n"
        ),
    },
    {
        "provider_message_id": "AAQkAGM2-demo-0005",
        "sender": "tests@jumeirah.ae",
        "subject": "Booking (partial template)",
        "body": "TFN: 007765432\nDate: 2026-12-10\nLanguage: Tagalog\n",
    },
]


def fetch_mock_inbox(since: datetime | None = None) -> list[MockOutlookMessage]:
    return [
        MockOutlookMessage(
            provider_message_id=t["provider_message_id"],
            sender=t["sender"],
            subject=t["subject"],
            body=t["body"],
            received_at=received,
        )
        for t, received in zip(
            DEMO_INBOX_TEMPLATES,
            [
                datetime(2026, 12, 5, 5, 30, tzinfo=UTC),
                datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
                datetime(2026, 12, 6, 7, 10, tzinfo=UTC),
                datetime(2026, 12, 6, 9, 45, tzinfo=UTC),
                datetime(2026, 12, 6, 11, 0, tzinfo=UTC),
            ],
            strict=False,
        )
    ]


@dataclass
class MockTeamsLaunch:
    meeting_ref: str
    call_ref: str
    recording_item_id: str
    join_url: str


def launch_mock_teams_call(exam_ref: str, principal_ref: str) -> MockTeamsLaunch:
    seed = hashlib.sha256(f"{exam_ref}:{principal_ref}".encode()).hexdigest()
    return MockTeamsLaunch(
        meeting_ref=f"mock-meeting-{seed[:12]}",
        call_ref=f"mock-call-{seed[12:24]}",
        recording_item_id=f"mock-recording-{seed[24:36]}",
        join_url=f"https://teams.example.com/l/mock/{seed[:16]}",
    )


def confirm_mock_recording(meeting_ref: str) -> dict:
    seed = hashlib.sha256(meeting_ref.encode()).hexdigest()
    return {
        "drive_id": "mock-drive-01",
        "item_id": f"mock-recording-{seed[:16]}",
        "name": f"Teams-recording-{meeting_ref}.mp4",
        "duration_seconds": 1740,
        "detected_at": datetime.now(UTC).isoformat(),
        "state": "DETECTED",
    }


def mock_transcribe(recording_item_id: str, language: str) -> dict:
    """Synthetic diarized transcript + translation fixture (no real media, no TFN data)."""
    seed = hashlib.sha256(f"{recording_item_id}:{language}".encode()).hexdigest()
    segments = [
        {"speaker": "Linguist", "start_ms": 0, "end_ms": 8000,
         "original": "مرحبا، أنا المترجم. أهلاً بك.",
         "translation": "Hello, I am the interpreter. Welcome."},
        {"speaker": "Student", "start_ms": 8500, "end_ms": 16000,
         "original": "شكراً، أنا متوتر قليلاً.",
         "translation": "Thank you, I am a little nervous."},
        {"speaker": "Linguist", "start_ms": 16500, "end_ms": 26000,
         "original": "سأترجم كل سؤال بدقة، خذ وقتك.",
         "translation": "I will translate each question accurately, take your time."},
    ]
    return {
        "job_id": f"mock-tr-{seed[:12]}",
        "language": language,
        "segments": segments,
        "diarization": True,
        "translation": True,
    }


def mock_checklist_findings(segments: list[dict]) -> list[dict]:
    """Advisory-only provisional findings mapped to checklist item codes."""
    findings = [
        {"item_code": "GREETING", "status": "PASS", "certainty": "OBSERVED",
         "evidence_ms": [0, 8000], "note": "Interpreter greeting observed in transcript."},
        {"item_code": "COMPLETE_TRANSLATION", "status": "PASS", "certainty": "OBSERVED",
         "evidence_ms": [16500, 26000], "note": "No omitted questions detected in synthetic transcript."},
        {"item_code": "NO_COACHING", "status": "PASS", "certainty": "POSSIBLE",
         "evidence_ms": None, "note": "No coaching language found, but audio-only evidence."},
    ]
    return findings


def mock_mdm_telemetry(asset_tag: str, mdm_ref: str) -> dict:
    seed = int(hashlib.sha256(asset_tag.encode()).hexdigest()[:8], 16)
    battery = 35 + seed % 60
    storage = 800 + seed % 40000
    return {
        "battery_level": battery,
        "storage_free_mb": storage,
        "teams_signed_in": True,
        "android_version": "14",
        "last_sync": datetime.now(UTC).isoformat(),
        "mdm_ref": mdm_ref,
    }

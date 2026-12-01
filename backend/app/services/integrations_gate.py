"""Integration gate: returns the mock adapter unless a provider connection is explicitly
enabled with mode=live (which requires configured credentials outside the repo)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import settings
from app.integrations.mock_adapters import (
    confirm_mock_recording,
    launch_mock_teams_call,
)
from app.models.iam import ProviderConnection
from app.models.ops import TeamsAccount, TeamsSession
from app.models.quality import ExamRecordingLink
from app.services.media_qa import index_mock_recording, match_recording_to_exam


def connection(db: Session, provider: str, scope: str) -> ProviderConnection:
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.provider == provider, ProviderConnection.scope == scope
        )
    ).scalar_one_or_none()
    if conn is None:
        conn = ProviderConnection(provider=provider, scope=scope, mode="mock", enabled=False)
        db.add(conn)
        db.flush()
    return conn


def is_live(db: Session, provider: str, scope: str) -> bool:
    conn = connection(db, provider, scope)
    return conn.enabled and conn.mode == "live" and not settings.demo_mode


def teams_adapter(db: Session):
    return TeamsAdapter(db)


class TeamsAdapter:
    def __init__(self, db: Session):
        self.db = db

    def prepare_session(self, db: Session, exam, teams_account_id: uuid.UUID | None,
                        request=None) -> TeamsSession:
        live = is_live(db, "graph", "teams")
        account = None
        if teams_account_id:
            account = db.get(TeamsAccount, teams_account_id)
            if account is None:
                raise ValueError("teams account not found")
        if account is None:
            account = db.execute(
                select(TeamsAccount).where(TeamsAccount.status == "ACTIVE")
            ).scalars().first()
        session = TeamsSession(
            exam_id=exam.id,
            teams_account_id=account.id if account else None,
            mode="SCHEDULED_PILOT" if live else "DIRECT_CALL",
            observed_state="NOT_STARTED",
        )
        if account is not None:
            if live:
                raise ValueError(
                    "live Teams calls disabled: request Entra app registration + tenant "
                    "admin consent, configure credentials, then enable the connection"
                )
            launch = launch_mock_teams_call(exam.exam_ref, account.principal_ref)
            session.meeting_ref = launch.join_url
            session.call_ref = launch.call_ref
            session.calendar_event_ref = launch.meeting_ref
        db.add(session)
        db.flush()
        audit(db, request, "teams.session_prepared", "teams_session", session.id,
              {"mode": session.mode, "mock": not live})
        return session


def confirm_recording_for_exam(db: Session, exam_id: uuid.UUID,
                               teams_session_id: uuid.UUID, request=None) -> ExamRecordingLink:
    session = db.get(TeamsSession, teams_session_id)
    if session is None or str(session.exam_id) != str(exam_id):
        raise ValueError("teams session not found for exam")
    if session.recording_confirmed_at is not None:
        link = db.execute(
            select(ExamRecordingLink).where(ExamRecordingLink.exam_id == exam_id)
        ).scalars().first()
        if link:
            return link
    info = confirm_mock_recording(session.call_ref or str(session.id))
    rec = index_mock_recording(
        db,
        drive_id=info["drive_id"],
        item_id=info["item_id"],
        name=info["name"],
        duration_seconds=info["duration_seconds"],
        actor_request=request,
    )
    link = match_recording_to_exam(db, rec.id, uuid.UUID(str(exam_id)),
                                   match_method="TEAMS_CONFIRM", actor_request=request)
    session.recording_confirmed_at = datetime.now(UTC)
    session.observed_state = "RECORDING_CONFIRMED"
    db.flush()
    return link

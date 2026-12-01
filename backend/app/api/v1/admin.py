from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import settings
from app.core.db import get_db
from app.core.security import get_current_user, require_roles, require_scope
from app.models.iam import (
    AuditEvent,
    Job,
    Notification,
    PolicyVersion,
    ProviderConnection,
)
from app.services.integrations_gate import connection, is_live
from app.services.notifications import list_for_user
from app.worker import jobs as job_handlers  # noqa: F401 — registers handlers
from app.worker.runner import lease_next, reclaim_expired_leases, run_job

router = APIRouter(tags=["admin"])


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = list_for_user(db, user.id)
    return [
        {"id": str(n.id), "event_key": n.event_key, "subject": n.subject, "body": n.body,
         "channel": n.channel, "status": n.status, "created_at": n.created_at,
         "acknowledged_at": n.acknowledged_at}
        for n in rows
    ]


@router.post("/notifications/{notification_id}/acknowledge")
def acknowledge(notification_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                user=Depends(get_current_user)):
    n = db.get(Notification, notification_id)
    if n is None or n.recipient_id != user.id:
        raise HTTPException(404, "notification not found")
    n.status = "ACKNOWLEDGED"
    n.acknowledged_at = datetime.now(UTC)
    db.commit()
    return {"id": str(n.id), "status": n.status}


@router.get("/assistant/query")
def assistant_get(q: str, db: Session = Depends(get_db), user=Depends(require_scope("assistant"))):
    from app.services.assistant import answer
    a = answer(db, q)
    return {"question": a.question, "tool_used": a.tool_used, "answer": a.answer,
            "evidence": a.evidence, "certainty": a.certainty,
            "constraints": "Read-only grounded tools; no arbitrary SQL; no write actions."}


@router.get("/admin/integrations")
def integrations(db: Session = Depends(get_db), user=Depends(require_scope("admin"))):
    rows = db.execute(select(ProviderConnection)).scalars().all()
    return [
        {"id": str(c.id), "provider": c.provider, "scope": c.scope, "enabled": c.enabled,
         "mode": c.mode, "health_state": c.health_state,
         "live_capable": is_live(db, c.provider, c.scope)}
        for c in rows
    ]


class EnableBody(BaseModel):
    enabled: bool
    mode: str = "mock"


@router.post("/admin/integrations/{provider}/{scope}/enable")
def enable_integration(provider: str, scope: str, body: EnableBody, request: Request,
                       db: Session = Depends(get_db), user=Depends(require_roles("ADMIN"))):
    conn = connection(db, provider, scope)
    if body.mode == "live":
        if settings.demo_mode:
            raise HTTPException(409, "demo_mode is on; live provider calls are disabled. "
                                     "Set RIS_DEMO_MODE=false and configure credentials first.")
        if not conn.secret_ref:
            raise HTTPException(409, "no secret_ref configured for this connection")
    conn.enabled = body.enabled
    conn.mode = body.mode
    audit(db, request, "integration.enabled_changed", "provider_connection", conn.id,
          {"enabled": body.enabled, "mode": body.mode})
    db.commit()
    return {"provider": provider, "scope": scope, "enabled": conn.enabled, "mode": conn.mode}


@router.post("/admin/integrations/{provider}/{scope}/test")
def test_integration(provider: str, scope: str, request: Request,
                     db: Session = Depends(get_db), user=Depends(require_scope("admin"))):
    conn = connection(db, provider, scope)
    conn.last_checked_at = datetime.now(UTC)
    conn.health_state = "MOCK_OK" if conn.mode == "mock" else "LIVE_UNVERIFIED"
    db.commit()
    return {"provider": provider, "scope": scope, "health_state": conn.health_state,
            "note": "Mock self-test only; live verification requires credentials."}


@router.get("/admin/jobs")
def list_jobs(db: Session = Depends(get_db), user=Depends(require_scope("admin"))):
    rows = db.execute(select(Job).order_by(Job.created_at.desc()).limit(100)).scalars().all()
    return [{"id": str(j.id), "type": j.type, "state": j.state, "attempts": j.attempts,
             "next_run_at": j.next_run_at, "last_error": j.last_error[:200]}
            for j in rows]


@router.post("/admin/jobs/{job_id}/retry")
def retry_job(job_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
              user=Depends(require_scope("admin"))):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    job.state = "PENDING"
    job.next_run_at = datetime.now(UTC)
    audit(db, request, "job.retried", "job", job.id, {})
    db.commit()
    return {"id": str(job.id), "state": job.state}


@router.post("/admin/jobs/run")
def run_jobs(request: Request, db: Session = Depends(get_db),
             user=Depends(require_scope("admin"))):
    stats = {"processed": 0, "succeeded": 0, "failed": 0}
    reclaim_expired_leases(db)
    for _ in range(50):
        job = lease_next(db)
        if job is None:
            break
        stats["processed"] += 1
        if run_job(db, job):
            stats["succeeded"] += 1
        else:
            stats["failed"] += 1
    db.commit()
    return stats


@router.get("/audit")
def audit_log(entity_type: str | None = None, db: Session = Depends(get_db),
              user=Depends(require_scope("audit"))):
    q = select(AuditEvent).order_by(AuditEvent.at.desc()).limit(200)
    if entity_type:
        q = q.where(AuditEvent.entity_type == entity_type)
    rows = db.execute(q).scalars().all()
    return [{"at": a.at, "actor": a.actor_label, "action": a.action,
             "entity_type": a.entity_type, "entity_id": a.entity_id,
             "safe_change": a.safe_change} for a in rows]


@router.get("/admin/policies")
def policies(db: Session = Depends(get_db), user=Depends(require_scope("admin"))):
    rows = db.execute(select(PolicyVersion).order_by(PolicyVersion.key)).scalars().all()
    return [{"id": str(p.id), "key": p.key, "version": p.version, "payload": p.payload,
             "approved_by": p.approved_by, "effective_at": p.effective_at} for p in rows]


@router.get("/admin/settings")
def admin_settings(db: Session = Depends(get_db), user=Depends(require_scope("admin"))):
    return {
        "demo_mode": settings.demo_mode,
        "no_send_mode": settings.no_send_mode,
        "invoice_cutoff_day": settings.invoice_cutoff_day,
        "daily_report_time": settings.daily_report_time,
        "eligibility_weights": settings.eligibility_weights,
        "live_graph_enabled": settings.live_graph_enabled,
        "live_mdm_enabled": settings.live_mdm_enabled,
        "live_ai_enabled": settings.live_ai_enabled,
    }


class DryRunBody(BaseModel):
    rows: list[dict]


@router.post("/migration/dry-run")
def migration_dry_run(body: DryRunBody, request: Request, db: Session = Depends(get_db),
                      user=Depends(require_roles("ADMIN"))):
    """Stage historical rows without touching operational tables; report mapping issues."""
    from app.services.migration import dry_run
    result = dry_run(db, body.rows, actor_request=request)
    db.commit()
    return result


@router.post("/migration/{batch_id}/commit")
def migration_commit(batch_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                     user=Depends(require_roles("ADMIN"))):
    from app.services.migration import commit
    try:
        result = commit(db, batch_id, actor_request=request)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return result


# ---- Data governance & retention (M32) ----


class RetentionPolicyBody(BaseModel):
    data_class: str
    duration_days: int
    approval: str = ""


@router.get("/admin/retention/policies")
def list_retention_policies(db: Session = Depends(get_db),
                            user=Depends(require_roles("ADMIN"))):
    from app.services.governance import latest_policies
    return [
        {"id": str(p.id), "data_class": p.data_class, "version": p.version,
         "duration_days": p.duration_days, "approval": p.approval}
        for p in latest_policies(db)
    ]


@router.post("/admin/retention/policies", status_code=201)
def create_retention_policy(body: RetentionPolicyBody, request: Request,
                            db: Session = Depends(get_db),
                            user=Depends(require_roles("ADMIN"))):
    from app.services.governance import create_policy
    try:
        policy = create_policy(db, body.data_class, body.duration_days,
                               body.approval, actor_request=request)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(policy.id), "data_class": policy.data_class,
            "version": policy.version, "duration_days": policy.duration_days}


@router.post("/admin/retention/evaluate")
def evaluate_retention(request: Request, db: Session = Depends(get_db),
                       user=Depends(require_roles("ADMIN"))):
    from app.services.governance import evaluate_retention
    result = evaluate_retention(db, actor_request=request)
    db.commit()
    return result


@router.get("/admin/legal-holds")
def list_legal_holds(db: Session = Depends(get_db),
                     user=Depends(require_roles("ADMIN"))):
    from app.models.iam import LegalHold
    rows = db.execute(select(LegalHold).order_by(LegalHold.created_at.desc()).limit(200)).scalars().all()
    return [
        {"id": str(h.id), "entity_type": h.entity_type, "entity_id": h.entity_id,
         "reason": h.reason, "state": h.state, "created_at": h.created_at}
        for h in rows
    ]


class LegalHoldBody(BaseModel):
    entity_type: str
    entity_id: str
    reason: str = ""


@router.post("/admin/legal-holds", status_code=201)
def place_legal_hold(body: LegalHoldBody, request: Request,
                     db: Session = Depends(get_db),
                     user=Depends(require_roles("ADMIN"))):
    from app.services.governance import place_legal_hold
    try:
        hold = place_legal_hold(db, body.entity_type, body.entity_id, body.reason,
                                actor_request=request)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return {"id": str(hold.id), "entity_type": hold.entity_type,
            "entity_id": hold.entity_id, "state": hold.state}


@router.post("/admin/legal-holds/{hold_id}/release")
def release_legal_hold(hold_id: uuid.UUID, request: Request,
                       db: Session = Depends(get_db),
                       user=Depends(require_roles("ADMIN"))):
    from app.services.governance import release_legal_hold
    try:
        hold = release_legal_hold(db, hold_id, actor_request=request)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None
    db.commit()
    return {"id": str(hold.id), "state": hold.state}

"""Durable PostgreSQL-backed job queue (M31) — leased jobs, bounded retries, no
sensitive payload logging."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.iam import Job, JobAttempt

log = logging.getLogger("ris.worker")

MAX_LEASE_MINUTES = 10


def enqueue(
    db: Session,
    *,
    type: str,
    payload: dict | None = None,
    idempotency_key: str | None = None,
    run_at: datetime | None = None,
    max_attempts: int = 5,
) -> Job:
    key = idempotency_key or f"{type}:{uuid.uuid4().hex}"
    existing = db.execute(
        select(Job).where(Job.idempotency_key == key)
    ).scalar_one_or_none()
    if existing:
        return existing
    job = Job(
        type=type,
        payload=payload or {},
        idempotency_key=key,
        next_run_at=run_at or datetime.now(UTC),
        max_attempts=max_attempts,
    )
    db.add(job)
    db.flush()
    return job


def lease_next(db: Session) -> Job | None:
    now = datetime.now(UTC)
    job = db.execute(
        select(Job)
        .where(
            Job.state.in_(["PENDING", "RETRY_WAIT"]),
            Job.next_run_at <= now,
        )
        .order_by(Job.next_run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalars().first()
    if job is None:
        return None
    job.state = "RUNNING"
    job.lease_until = now + timedelta(minutes=MAX_LEASE_MINUTES)
    job.attempts += 1
    db.add(JobAttempt(job_id=job.id, attempt_no=job.attempts))
    db.flush()
    return job


HANDLERS: dict[str, callable] = {}


def handler(name: str):
    def register(fn):
        HANDLERS[name] = fn
        return fn

    return register


def run_job(db: Session, job: Job) -> bool:
    fn = HANDLERS.get(job.type)
    attempt = db.execute(
        select(JobAttempt)
        .where(JobAttempt.job_id == job.id)
        .order_by(JobAttempt.attempt_no.desc())
    ).scalars().first()
    try:
        if fn is None:
            raise LookupError(f"no handler registered for job type {job.type}")
        fn(db, job.payload or {})
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        log.warning("job %s failed: %s", job.idempotency_key, err)
        if attempt:
            attempt.ended_at = datetime.now(UTC)
            attempt.error_code = err[:200]
        if job.attempts >= job.max_attempts:
            job.state = "FAILED"
            job.last_error = err[:2000]
        else:
            job.state = "RETRY_WAIT"
            job.next_run_at = datetime.now(UTC) + timedelta(
                seconds=min(300, 5 * 2 ** job.attempts)
            )
        db.flush()
        return False
    if attempt:
        attempt.ended_at = datetime.now(UTC)
    job.state = "SUCCEEDED"
    job.lease_until = None
    db.flush()
    return True


def run_pending_jobs(db: Session, max_jobs: int = 50) -> dict:
    ran = ok = failed = 0
    while ran < max_jobs:
        job = lease_next(db)
        if job is None:
            break
        ran += 1
        if run_job(db, job):
            ok += 1
        else:
            failed += 1
    return {"ran": ran, "succeeded": ok, "failed": failed}


def reclaim_expired_leases(db: Session) -> int:
    now = datetime.now(UTC)
    rows = db.execute(
        text(
            "UPDATE jobs SET state='PENDING', lease_until=NULL "
            "WHERE state='RUNNING' AND lease_until < :now RETURNING id"
        ),
        {"now": now},
    ).fetchall()
    return len(rows)

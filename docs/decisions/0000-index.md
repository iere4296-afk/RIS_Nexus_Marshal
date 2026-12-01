# Architecture Decision Records

## 0001 — Runtime shape and local PostgreSQL
- Modular monolith: one FastAPI app + one worker process, PostgreSQL (16) via SQLAlchemy 2.0 + Alembic.
- The sandbox has no Docker daemon and no root, so local verification uses `pgserver`
  (pip-bundled PostgreSQL binaries) via `make db-up-local`. `docker-compose.yml` is the
  canonical deployment path on any host with Docker.
- Alternative considered: SQLite fallback — rejected; blueprint requires real PostgreSQL
  features (exclusion constraints, row locking).

## 0002 — Reservations and concurrency
- Exclusive resources (linguist slot, device, Teams account) are guarded by a
  `resource_reservations` table with a PostgreSQL EXCLUDE constraint over
  `tsrange(starts_at, ends_at)` for `resource_type+resource_id` active rows.
- Pooled resources use `SELECT ... FOR UPDATE` on canonical rows in stable id order,
  with bounded retry. Application pre-checks alone are never trusted (§7.3).

## 0003 — Live integration gates
- All Microsoft/MDM/AI adapters ship with a mock implementation; `provider_connections`
  rows start `enabled=false`, and live calls require an explicit admin enablement +
  configured credentials (never stored in repo). Demo mode forces `no-send` comms.
- AI extraction is advisory-only; booking approval and invoice approval always require
  a human with the right role.

## 0004 — Finance math
- `Numeric(18,4)` columns; Python `decimal` in services; no floats. Currencies never
  summed across codes; AED equivalents computed from locked `fx_quotes` rows.

## 0005 — Identity
- Demo auth issues signed JWTs; passwords hashed with PBKDF2-HMAC-SHA256 (stdlib,
  no native build deps). Production SSO (Entra) plugs in via `users.identity_subject`.
- TFN stored as text, leading zeros preserved; never used alone as dedupe key.

## 0006 — State machines
- Independent status columns per §7.1; transitions only via service commands exposed as
  POST endpoints; every transition writes `audit_events`.

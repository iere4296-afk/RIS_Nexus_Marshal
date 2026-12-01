# RIS Nexus

[![CI](https://github.com/iere4296-afk/RIS_Nexus_Marshal/actions/workflows/ci.yml/badge.svg)](https://github.com/iere4296-afk/RIS_Nexus_Marshal/actions/workflows/ci.yml)

AI-powered **Remote Interpretation Services (RIS) Operations ERP** — built from scratch (no Odoo,
ERPNext, Frappe, n8n or any low-code platform) for The Kreative Company's driving-translation
examination business in Dubai.

## Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 |
| Frontend | Next.js 14 (App Router), TypeScript, Tailwind CSS (light/dark themes) |
| Auth | JWT bearer tokens, PBKDF2 password hashing, role→scope RBAC |
| Background work | Native DB-backed job queue (idempotency keys, retry, dead-letter) |
| AI/automation | Native, deterministic: grounded read-only assistant, template-based booking intake extraction, result auto-matching, rule engines (eligibility, device health, investigations) |
| Tests | pytest (139 tests), ruff lint, Next.js production build, GitHub Actions CI |

## Modules (blueprint M01–M32)

- **Booking intake (M02)** — Outlook-style inbox, deterministic extraction, duplicate/cancel/reschedule handling, human approve/reject.
- **Registry (M03/M06/M09)** — students (TFN-preserving), linguists, centres, languages, exam types.
- **Scheduling & eligibility (M04/M05/M07)** — IANA-aware exam lifecycle, hard filters + explainable ranking, DB-level reservation guard (trigger), offer tokens.
- **Live operations (M08/M10)** — day-of timeline, readiness, exam state machine, Teams meeting launch (mock).
- **Devices (M10)** — asset lifecycle, MDM state, battery telemetry, exam-readiness risk scan, maintenance orders.
- **Recordings & QA (M11–M14)** — Teams/OneDrive recording discovery (mock), matching to exams, checklist-based QA review with human verification.
- **Results & analytics (M15–M17)** — staged RTA result imports with dry-run, auto/secondary/ambiguous matching, explicit-denominator analytics, **three-consecutive-failure investigation cases** (exactly-one-case guarantee, evidence with certainty labels, never a guessed root cause).
- **Finance (M21–M28)** — the quarterly payment engine:
  - Dubai-calendar invoice deadline (3rd of following month), December earnings roll to next year's March.
  - Append-only deferral timeline (late invoice / missing invoice / not approved / not transferred / partial residual).
  - Batch lifecycle with **maker-checker** (preparer cannot approve own batch), export, bank reconciliation idempotent on scoped transfer references, never settling beyond the approved balance.
- **Portal (M29)** — linguist self-service: assignments, monthly statements, invoice upload (one logical invoice per month, duplicate hashes flagged not re-posted), settlement history with masked references.
- **Administration (M30–M32)** — integration gates (mock vs live, per provider+scope), native job queue, audit trail, policy versions, settings, and the **grounded assistant** (read-only tools, no arbitrary SQL, no write actions).

## Running locally

### With Docker (recommended)

```bash
cp .env.example .env        # then edit RIS_JWT_SECRET
docker compose up -d --build
# API       http://localhost:8000  (OpenAPI at /docs)
# Frontend  http://localhost:3000
```

Demo accounts (password `Demo#Pass1`): `ceo@` `manager@` `operator@` `finance@` `admin@`
`qa@` `linguist@tkc-demo.ae`.

### Without Docker

```bash
make install-backend install-frontend
export RIS_DATABASE_URL=postgresql+psycopg2://ris:ris@localhost:55432/risnexus
cd backend && alembic upgrade head && python -m app.seeds.seed_demo
make run-backend   # terminal 1
make run-frontend  # terminal 2
```

## Verification

```bash
make verify   # ruff + pytest + next build
```

Backend tests spin up their own ephemeral PostgreSQL (via `pgserver`) and run Alembic to head
before every session — no shared state. See `docs/verification-log.md` for the recorded runs and
`docs/build-status.md` for the module-by-module traceability ledger.

## Live integrations — what is deliberately gated

Everything ships in **mock mode**. Flipping a provider/scope to live mode requires the credentials,
permissions and company approvals listed in `docs/integrations-runbook.md` (Microsoft Entra tenant
consent for Outlook/Teams/OneDrive Graph scopes, Twilio/WhatsApp business verification, OpenAI/
Azure Speech keys for transcription, bank file-transfer SFTP credentials, RTA result feed access).
The admin UI shows each gate's state and a health test per provider.

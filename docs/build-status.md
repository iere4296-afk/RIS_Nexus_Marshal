# RIS Nexus — Build Status Ledger

> Authoritative traceability from blueprint module IDs to code, tests and verification evidence.
> Status values: `IMPLEMENTED` (code + passing tests) · `MOCK-TESTED` (works against mock adapters) ·
> `PARTIAL` (subset of contract) · `BLOCKED` (needs credential/approval) · `PLANNED`.
>
> Tests are consolidated into four suites + one API surface suite: `tests/test_api.py`
> (auth/RBAC/every router), `tests/test_booking_eligibility_reservations.py`,
> `tests/test_finance_rules.py` (blueprint §8.5 worked scenarios), and
> `tests/test_results_investigations.py`. Commands and observed results live in
> `docs/verification-log.md`.

## Functional modules M01–M32

| Module | Name | Status | Primary code | Tests | Notes |
|---|---|---|---|---|---|
| M01 | Executive command centre | IMPLEMENTED | `app/services/kpis.py`, `app/api/v1/dashboard.py`, `frontend/app/(app)/page.tsx` | `test_api.py::test_dashboard_summary_for_manager`, `test_daily_report_for_ceo` | KPIs from DB; daily report snapshots + regeneration job |
| M02 | AI booking inbox | IMPLEMENTED | `app/services/booking_intake.py`, `app/api/v1/bookings.py`, `frontend/app/(app)/bookings` | `test_booking_eligibility_reservations.py` | deterministic template parse + duplicate/cancel/reschedule handling; human approve/reject |
| M03 | Student registry | IMPLEMENTED | `app/models/registry.py`, `app/api/v1/registry.py` | `test_api.py::test_registry_lists`, `test_students_analytics` | TFN text preserved; attempt history endpoint |
| M04 | Examination lifecycle | IMPLEMENTED | `app/services/exam_service.py`, `app/api/v1/scheduling.py` | `test_booking_eligibility_reservations.py`, `test_api.py::test_scheduling_exams_and_schedule` | state machine transitions, reschedule, meeting links |
| M05 | Intelligent scheduling | IMPLEMENTED | `app/services/eligibility.py` | `test_booking_eligibility_reservations.py` | hard filters + explainable ranking + DB-level reservation guard |
| M06 | Global linguist management | IMPLEMENTED | `app/models/registry.py`, `app/api/v1/registry.py` | `test_api.py::test_registry_lists` | quals, TZ, hours, leave, quality scores |
| M07 | Offer & confirmation | IMPLEMENTED | `app/services/offers.py` | `test_booking_eligibility_reservations.py` | expiring tokens, reply classification |
| M08 | Live operations control | IMPLEMENTED | `app/api/v1/operations.py` | `test_api.py::test_operations_today` | today timeline, readiness, transitions, Teams launch (mock) |
| M09 | Driving centre management | IMPLEMENTED | `app/models/registry.py`, `app/api/v1/registry.py` | `test_api.py::test_registry_lists` | canonical codes + aliases |
| M10 | Staff, resources & devices | IMPLEMENTED | `app/models/ops.py`, `app/api/v1/devices.py`, `app/services/device_health.py` | `test_booking_eligibility_reservations.py`, `test_api.py::test_devices_list_and_health` | shifts, capacity, reservations, asset lifecycle |
| M11 | Teams integration | MOCK-TESTED | `app/integrations/mock_adapters.py`, `app/services/integrations_gate.py` | `test_api.py::test_admin_integrations_gate_defaults` | mock launch/recording confirm; live blocked on tenant consent |
| M12 | OneDrive recordings | MOCK-TESTED | `app/integrations/mock_adapters.py`, `app/api/v1/quality.py` | `test_api.py::test_recordings_and_qa_reads` | discovery + matching + missing alerts |
| M13 | Multilingual speech processing | MOCK-TESTED | `app/services/media_qa.py`, `app/integrations/mock_adapters.py` | `test_api.py::test_recordings_and_qa_reads` | synthetic transcript fixtures; advisory only |
| M14 | QA checklist | IMPLEMENTED | `app/services/media_qa.py`, `app/api/v1/quality.py` | `test_api.py::test_recordings_and_qa_reads` | versioned checklists, human verify |
| M15 | Official RTA result import | IMPLEMENTED | `app/services/results.py`, `app/api/v1/intelligence.py` | `test_results_investigations.py` | staged import (dry-run), revisions, exact/secondary/ambiguous matching |
| M16 | Student performance analytics | IMPLEMENTED | `app/services/analytics.py` | `test_results_investigations.py::test_analytics_explicit_denominators` | explicit denominators per §7.5 |
| M17 | Repeated failure investigation | IMPLEMENTED | `app/services/investigations.py`, `app/api/v1/intelligence.py` | `test_results_investigations.py` | 3rd-failure trigger, exactly-one-case dedupe, evidence certainty labels |
| M18 | Android device asset registry | IMPLEMENTED | `app/models/ops.py`, `app/api/v1/devices.py` | `test_api.py::test_devices_list_and_health` | tags, assignments, history |
| M19 | Device telemetry & readiness | MOCK-TESTED | `app/integrations/mock_adapters.py`, `app/services/device_health.py` | `test_api.py::test_devices_list_and_health` | freshness states; manual checks; pre-exam risk scan |
| M20 | Maintenance & incidents | IMPLEMENTED | `app/api/v1/devices.py` | `test_api.py::test_devices_list_and_health` | work orders, incidents |
| M21 | Linguist contracts & earnings | IMPLEMENTED | `app/services/finance.py`, `app/api/v1/finance.py` | `test_finance_rules.py` | versioned effective-dated contracts, accrual entries with calculation |
| M22 | Monthly invoice compliance | IMPLEMENTED | `app/services/invoices.py` | `test_finance_rules.py` | channels, deadline rule (3rd following month), late rule §8.4(3), reviews |
| M23 | Quarterly payment eligibility | IMPLEMENTED | `app/services/finance.py`, `app/services/finance_cycle.py` | `test_finance_rules.py` (§8.4 algorithm + all §8.5 deferral scenarios) | original cycle immutable; append-only deferral timeline |
| M24 | Payment batches & reconciliation | IMPLEMENTED | `app/services/finance_cycle.py`, `app/api/v1/finance.py` | `test_finance_rules.py`, `test_api.py::test_batch_lifecycle_maker_checker` | maker-checker, export, idempotent reconciliation, over-settlement blocked |
| M25 | Linguist portal | IMPLEMENTED | `app/api/v1/portal.py`, `frontend/app/(app)/portal` | `test_api.py::test_portal_reads_for_linguist`, `test_portal_denied_for_operator` | scoped own data, invoice upload, masked references |
| M26 | Communications & alerts | IMPLEMENTED | `app/services/notifications.py`, `app/api/v1/admin.py` | `test_api.py::test_notifications_list_and_ack` | dedupe keys, no-send demo mode |
| M27 | CEO AI assistant | IMPLEMENTED | `app/services/assistant.py`, `app/api/v1/admin.py` | `test_api.py::test_assistant_query_grounded` | grounded read-only typed tools only, no SQL path |
| M28 | Administration & access | IMPLEMENTED | `app/core/security.py`, `app/api/v1/admin.py` | `test_api.py` (RBAC matrix) | roles→scopes, policy versions, integration gates |
| M29 | Audit, exports & reporting | IMPLEMENTED | `app/core/audit.py`, `app/api/v1/admin.py` | `test_api.py::test_audit_trail_readable_by_ceo_and_admin` | append-only audit events |
| M30 | Historical migration | IMPLEMENTED | `app/services/migration.py`, `app/api/v1/admin.py` | `test_governance_migration.py` | content-hash idempotent dry-run + commit; FK validation, duplicate-ref detection, non-repeatable commit |
| M31 | Integration ops & job control | IMPLEMENTED | `app/worker/jobs.py`, `app/worker/runner.py`, `app/api/v1/admin.py` | `test_api.py::test_admin_integrations_gate_defaults` | durable queue, retries, run-now |
| M32 | Data governance & retention | IMPLEMENTED | `app/services/governance.py`, `app/models/governance.py`, `app/api/v1/admin.py` | `test_governance_migration.py` | versioned retention policies, legal holds, expire-eligibility flagging (flags, never deletes) |

## Non-functional / cross-cutting

| Area | Status | Evidence |
|---|---|---|
| PostgreSQL schema & Alembic migration | IMPLEMENTED | `backend/migrations/versions/` (initial schema + reservation guard trigger), `tests/conftest.py` |
| Server-side authorization (RBAC) | IMPLEMENTED | `app/core/security.py`, `tests/test_api.py` |
| DB-level concurrency guards for reservations | IMPLEMENTED | `tests/test_booking_eligibility_reservations.py` (exclusive intervals + pooled capacity) |
| Worker + durable job queue | IMPLEMENTED | `app/worker/` |
| Docker Compose deployment config | DELIVERED | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` (not executed in sandbox — no Docker daemon) |
| Frontend (Next.js premium UI) | IMPLEMENTED | `frontend/` — production build passes, 13 routes; see `docs/verification-log.md` |
| Security threat model | DELIVERED | `docs/security-threat-model.md` |
| Runbooks | DELIVERED | `docs/runbooks/operations.md`, `docs/runbooks/deployment.md` |
| Integrations live-gate requirements | DELIVERED | `docs/integrations-runbook.md` |
| Verification evidence | CURRENT | `docs/verification-log.md` — 77 passed / 4 skipped, ruff clean, `next build` clean |

## Live integration credential / approval matrix

| Provider | Needs | Status |
|---|---|---|
| Microsoft Graph (Outlook/Teams/OneDrive) | Entra app registration, tenant admin consent, app-only or delegated scopes, secrets vault | BLOCKED — awaiting company Entra admin |
| Intune / Android Enterprise MDM | Intune license, admin consent for `DeviceManagementManagedDevices.Read.All`, enrolment of company phones | BLOCKED — awaiting company MDM admin |
| AI provider (transcription/translation/LLM) | Approved provider contract; **must not** receive TFNs, recordings, invoice/bank data without approval | BLOCKED — mock used |
| WhatsApp Business adapter | Meta WABA approval, template approvals | Disabled by default |
| Production hosting | Company approval of region/hosting; backup policy | PLANNED |
| Bank/Wise transfers | Finance approval; explicit human execution only | Out of MVP scope |
| RTA result feed | Authority access to official result publication | Fallback: manual staged CSV import |

## Known blockers / open decisions

- Exact quarterly transfer dates & corrected-invoice cutoff policy remain finance configuration
  gates (§8.3) — implemented as configurable policy with fail-to-review defaults.
- Live Microsoft/MDM/AI calls disabled; ADR 0003 in `docs/decisions/0000-index.md` records the gates.
- M30/M32 are now IMPLEMENTED: content-hash idempotent migration staging/commit and retention
  policy evaluation with legal-hold protection (`tests/test_governance_migration.py`, 10 tests).
  Retention flagging marks recordings `EXPIRE_ELIGIBLE` but never deletes; actual purge remains a
  manual, approval-gated runbook action by design.

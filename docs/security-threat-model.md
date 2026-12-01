# Security Threat Model (summary)

Assets: student TFNs + exam history, linguist identity/bank-adjacent data, exam recordings,
invoice/bank settlement records, audit trail.

Trust boundaries: browser ↔ Next.js server ↔ FastAPI ↔ PostgreSQL; external providers (mock) and
future live Graph/MDM/AI providers behind explicit gates.

## Controls implemented

| Threat | Control |
|---|---|
| Unauthenticated access | All `/v1` endpoints require a signed JWT (HS256, PBKDF2-hashed passwords); `/health` only is open |
| Privilege escalation | Role→scope matrix enforced server-side per endpoint (`require_scope`); roles embedded in token, user must be active |
| Maker-checker bypass | Finance batch approve/export and invoice approval reject the preparer acting as approver |
| Booking/exam double-booking | DB-level reservation guard (EXCLUDE constraint) + pooled-resource `FOR UPDATE` ordering; application checks alone never trusted |
| Duplicate invoice payouts | One logical invoice per monthly obligation; duplicate document hashes flagged, never re-posted; settlements idempotent on scoped transfer reference |
| Overpayment | Reconciliation refuses settlements exceeding the approved allocation balance; paid obligations cannot re-enter a batch |
| Prompt/SQL injection via assistant | Assistant has no SQL execution path — typed read-only tools only, fixed tool registry, answers cite evidence |
| AI over-trust | Extraction/advisory outputs never auto-approve: booking candidates, invoice approvals and QA reviews require a named human decision |
| Audit tampering | `audit_events` append-only with actor, action, entity and correlation id; surfaced in admin UI |
| Secret leakage | No secrets in repo; `.env` git-ignored; mock mode default; transfer references masked in portal |

## Residual risks (production go-live)

- JWT secret management must move to a vault/KMS; rotate `RIS_JWT_SECRET` from the demo default.
- SSO (Entra) integration recommended before production; demo auth is local accounts only.
- Recording storage requires retention policy + regional residency enforcement when live.

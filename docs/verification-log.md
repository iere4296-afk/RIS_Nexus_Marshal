# Verification Log

Every verification command actually executed against the code in this repository, with results.
Environment: sandbox, UTC clock 2026-12-01, Python 3.12, Node 22, PostgreSQL via `pgserver`.

## Backend test suite

Command:

```bash
cd backend && python -m pytest tests/ -p no:warnings
```

Result (latest run, M30/M32 phase):

```
136 passed, 3 skipped
```

Result (initial run, after first fix phase):

```
77 passed, 4 skipped in 10.55s
```

Notes:
- Each session creates a fresh ephemeral database (`ris_test_<hex>`), runs `alembic upgrade head`
  (2 migrations: initial schema + reservation guard trigger), seeds demo data, and drops the DB
  at teardown.
- Skips are conditional tests (e.g. batch lifecycle when no eligible obligations exist for a far
  future cycle).

## Lint

```bash
cd backend && ruff check app tests
```

Result: `All checks passed!` (ruff config in `backend/ruff.toml`; E501 fixed, B008 ignored as the
FastAPI `Depends()` idiom).

## Backend service

```bash
cd backend && python scripts/pg_server.py &          # embedded PostgreSQL on .pgdata
RIS_DATABASE_URL=... uvicorn app.main:app --port 8000
```

Result: running; `/health` and `/health/db` return 200; OpenAPI lists ~90 `/v1` routes.

## Frontend production build

```bash
cd frontend && npm run build
```

Result: compiled successfully — 13 routes, first-load JS shared 87.3 kB:

```
/  /admin  /bookings  /devices  /exams  /finance  /linguists
/login  /portal  /quality  /results  /students  /_not-found
```

## Fixed during this verification phase

| Symptom | Root cause | Fix |
|---|---|---|
| 5 finance tests failed with `NoResultFound` on `PaymentAllocation` | `SessionLocal(autoflush=False)` — allocations added by `create_batch` were still pending when queried | enabled SQLAlchemy default `autoflush=True` in `app/core/db.py` and tests `conftest.py` |
| November-late invoice landed in 2028-06 instead of 2028-03 (§8.5 row 8) | late-invoice path deferred with `evaluated_cycle = current month`, pushing an extra quarter | defer at the original cycle per §8.4 rule 3, so earliest = `next(original_cycle)` |
| Duplicate transfer reference raised instead of returning the existing settlement | state check ran before idempotency lookup in `reconcile_transfer` | idempotency lookup moved first |
| Triple-failure case never opened | `on_result_revision` derived the streak from `official_outcome`, which was never stamped from the revised result | service now stamps the revised outcome onto the exam before walking the streak |
| Three finance routes double-prefixed (`/v1/finance/finance/...`) | route paths repeated the router prefix | corrected route paths in `app/api/v1/finance.py` |
| `test_staged_import_dry_run_then_commit` relied on seed exams | seed-dependent tests are fragile | test creates its own examination inline |
| Investigation tests passed FK-invalid trigger ids | random UUIDs instead of real `result_revisions` rows | tests create real revisions via `_revise` helper |

## M30/M32 completion phase (governance + historical migration)

New coverage — `backend/tests/test_governance_migration.py` (10 tests, all passing):

- Migration dry-run flags invalid TFN digits, unparseable dates, unknown centre/language/exam-type
  UUIDs, and duplicate external booking refs (within batch and against `ExamSourceLink` history).
- Dry-run is idempotent per content hash; re-dry-run of identical batch reuses the staged batch.
- Commit creates `Examination` + `ExamSourceLink` rows for clean rows, skips review rows, and
  refuses a batch containing any review rows; commit is non-repeatable.
- Retention: `evaluate_retention` flags recordings older than the policy cutoff as
  `EXPIRE_ELIGIBLE`, skips recordings under an ACTIVE legal hold, and releasing the hold unblocks
  flagging on the next evaluation.
- Governance: retention policies are versioned per data class; invalid data class or non-positive
  duration rejected.

Bug found and fixed during this phase:

| Symptom | Root cause | Fix |
|---|---|---|
| Retention stats counted flagged rows but DB rows stayed `KEEP` | `evaluate_retention` mutated rows while streaming a `.scalars()` cursor and never flushed; the caller's `db.refresh()` reloaded stale DB state, discarding the pending change (SQLAlchemy `refresh()` does not autoflush) | materialize candidates with `.scalars().all()` and `db.flush()` after the loop in `app/services/governance.py` |

## GitHub Actions CI

`.github/workflows/ci.yml` — two jobs on push/PR to `main`:

- `Backend`: pip install `-e ".[dev]"`, `ruff check app tests`, `pytest tests/` (pgserver-managed
  Postgres via `RIS_TEST_PGDATA`).
- `Frontend`: `npm ci`, `npm run build`.

First run failed collection: `from tests.conftest import auth_header` resolved locally because
`python -m pytest` puts the working directory on `sys.path`, but not under bare `pytest` in CI.
Fixed by adding `tests/__init__.py`. Latest run: both jobs green.

## Admin governance UI + live endpoint smoke

- `frontend/app/(app)/admin/page.tsx` now includes **Data governance & retention** (policy list,
  create-policy form, run-evaluation with result summary) and **Legal holds** (place, list,
  release) — wired to the M32 admin endpoints.
- `npm run build` clean; 13 routes compile.
- Live API smoke (uvicorn + urllib, admin role): login 200 · `GET /admin/retention/policies` 200 ·
  `POST` create policy 201 (versioned) · invalid data class 422 · `POST /admin/retention/evaluate`
  200 with per-class stats · `POST /admin/legal-holds` 201 `ACTIVE` · release 200 `RELEASED` ·
  unauthenticated `GET` 401.

## Not executed in sandbox

- `docker compose up` — no Docker daemon in this sandbox; compose file, Dockerfiles and health
  checks are provided as the canonical deployment path.
- Live integration calls — all adapters ship in mock mode by design (see
  `docs/integrations-runbook.md`).

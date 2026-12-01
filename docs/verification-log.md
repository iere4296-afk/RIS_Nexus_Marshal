# Verification Log

Every verification command actually executed against the code in this repository, with results.
Environment: sandbox, UTC clock 2026-12-01, Python 3.12, Node 22, PostgreSQL via `pgserver`.

## Backend test suite

Command:

```bash
cd backend && python -m pytest tests/ -p no:warnings
```

Result (latest run, after all fixes in this phase):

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

## Not executed in sandbox

- `docker compose up` — no Docker daemon in this sandbox; compose file, Dockerfiles and health
  checks are provided as the canonical deployment path.
- Live integration calls — all adapters ship in mock mode by design (see
  `docs/integrations-runbook.md`).

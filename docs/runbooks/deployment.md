# Deployment Runbook

## Environments

| Env | Path | Notes |
|---|---|---|
| Local demo | `docker compose up -d --build` | postgres + api + frontend, seeded demo data |
| Staging/Prod | compose or equivalent on an approved host | set real `RIS_JWT_SECRET`, `RIS_CORS_ORIGINS`; `RIS_SEED_DEMO=0` |

## First deployment checklist

1. `cp .env.example .env` → set a strong `RIS_JWT_SECRET` (vault-generated) and correct CORS origins.
2. `docker compose up -d --build` — api container runs `alembic upgrade head` then starts uvicorn.
3. Seed once for demo: keep `RIS_SEED_DEMO=1` on first boot only, then set to `0`.
4. Health: `GET /health` and `GET /health/db` must return 200; frontend loads at `:3000`.
5. Log in as `admin@tkc-demo.ae` and change demo passwords if exposed beyond localhost.

## Database

- Migrations are Alembic-managed; `alembic upgrade head` is idempotent and runs on container start.
- Backups: nightly `pg_dump` (not configured inside compose — wire to company policy).
- Migrations of historical data use the staged dry-run/commit API (`POST /v1/migration/dry-run`).

## Upgrades

```bash
git pull
docker compose build
docker compose up -d        # runs alembic to head automatically
```

## Job queue

- Background jobs are rows in the `jobs` table processed by the worker runner; retries with
  exponential backoff, dead-letter after max attempts. Retry manually from Admin → jobs.
- The worker is currently embedded via app lifespan; for scale-out, run
  `python -m app.worker.runner` as a separate container with the same DB URL.

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import (
    admin,
    auth,
    bookings,
    dashboard,
    devices,
    finance,
    intelligence,
    operations,
    portal,
    quality,
    registry,
    scheduling,
)
from app.core.config import settings
from app.core.db import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.worker import jobs  # noqa: F401 — registers job handlers
    yield


app = FastAPI(
    title="RIS Nexus API",
    version="0.1.0",
    description="AI-powered Remote Interpretation Services Operations ERP (demo build)",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in settings.cors_origins.split(",") if o],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    auth.router,
    dashboard.router,
    bookings.router,
    scheduling.router,
    registry.router,
    operations.router,
    devices.router,
    quality.router,
    intelligence.router,
    finance.router,
    portal.router,
    admin.router,
):
    app.include_router(router, prefix="/v1")


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name, "demo_mode": settings.demo_mode}


@app.get("/health/db")
def health_db():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "reachable"}

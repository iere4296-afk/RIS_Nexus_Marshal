from __future__ import annotations

import os
import uuid

import pgserver
import pytest
from sqlalchemy.orm import sessionmaker

_PGDATA = os.environ.get("RIS_TEST_PGDATA", "/workspace/.pgdata")
_TEST_DB = f"ris_test_{uuid.uuid4().hex[:10]}"


@pytest.fixture(scope="session", autouse=True)
def _pg_server():
    server = pgserver.get_server(_PGDATA)
    server.psql(f"DROP DATABASE IF EXISTS {_TEST_DB}")
    server.psql(f"CREATE DATABASE {_TEST_DB}")
    url = f"postgresql+psycopg2://postgres@/{_TEST_DB}?host={_PGDATA}"
    os.environ["RIS_DATABASE_URL"] = url
    from app.core.config import get_settings
    get_settings.cache_clear()
    import app.core.config as _cfg
    _cfg.settings = get_settings()

    from alembic import command
    from alembic.config import Config

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")

    from app.core.config import settings as _s
    print("ALEMBIC-USED URL vs SETTINGS:", url[:60], "|", _s.database_url[:60])

    from sqlalchemy import create_engine as _ce
    from sqlalchemy import text as _text
    _probe = _ce(url)
    with _probe.connect() as _c:
        _n = _c.execute(_text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")).scalar()
    _probe.dispose()
    assert _n and _n >= 78, f"test DB not migrated: {_n} tables"

    from app.core import db as core_db

    core_db.engine = core_db._make_engine(url)
    core_db.SessionLocal = sessionmaker(bind=core_db.engine, autoflush=True,
                                        expire_on_commit=False, future=True)
    from app.seeds.seed_demo import seed

    db = core_db.SessionLocal()
    seed(db)
    db.close()

    yield

    server.psql(f"DROP DATABASE IF EXISTS {_TEST_DB}")


@pytest.fixture
def db():
    from app.core.db import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def auth_header(client, email: str, password: str = "Demo#Pass1") -> dict:
    resp = client.post("/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

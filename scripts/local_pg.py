"""Start/ensure the local pgserver-backed PostgreSQL and print its URL.

Sandbox-friendly fallback (no Docker, no root). Production uses docker-compose.
Usage: python scripts/local_pg.py [--create risnexus]
"""
from __future__ import annotations

import sys

import pgserver


def main() -> None:
    db = pgserver.get_server("/workspace/.pgdata")
    url = db.get_uri()
    if "--create" in sys.argv:
        idx = sys.argv.index("--create")
        name = sys.argv[idx + 1]
        psql = lambda sql: db.psql(sql)  # noqa: E731
        exists = db.psql(
            "SELECT 1 FROM pg_database WHERE datname = '%s'" % name
        )
        if not exists.strip():
            db.psql(f"CREATE DATABASE {name}")
        print(f"postgresql+psycopg2://postgres@/risnexus?host=/workspace/.pgdata")
        return
    print(url)


if __name__ == "__main__":
    main()

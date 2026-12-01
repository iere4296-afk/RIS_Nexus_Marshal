"""Keep a local pgserver PostgreSQL instance running for the current sandbox session.

Usage: nohup python scripts/pg_server.py &   (see Makefile target `db-up-local`)
"""
from __future__ import annotations

import sys
import time

import pgserver


def main() -> None:
    data = sys.argv[1] if len(sys.argv) > 1 else "/workspace/.pgdata"
    server = pgserver.get_server(data)
    print("READY", server.get_uri(), flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()

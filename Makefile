.PHONY: help install-backend install-frontend db-up db-down seed test lint build run-backend run-frontend verify

help:
	@echo "RIS Nexus - make targets"
	@echo "  install-backend   pip install backend + dev deps"
	@echo "  install-frontend  npm install frontend"
	@echo "  db-up / db-down   start/stop docker-compose stack (postgres + api + frontend)"
	@echo "  seed              seed demo data into the configured database"
	@echo "  test              run backend test suite (own ephemeral Postgres)"
	@echo "  lint              ruff check app tests"
	@echo "  build             next build (frontend)"
	@echo "  run-backend       uvicorn on :8000"
	@echo "  run-frontend      next dev on :3000"
	@echo "  verify            lint + test + build"

install-backend:
	cd backend && pip install -e ".[dev]"

install-frontend:
	cd frontend && npm install --no-audit --no-fund

db-up:
	docker compose up -d --build

db-down:
	docker compose down

seed:
	cd backend && python -m app.seeds.seed_demo

test:
	cd backend && python -m pytest tests/

lint:
	cd backend && ruff check app tests

build:
	cd frontend && npm run build

run-backend:
	cd backend && uvicorn app.main:app --reload --port 8000

run-frontend:
	cd frontend && npm run dev

verify: lint test build
	@echo "verify OK"

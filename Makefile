.PHONY: dev services stop migrate revision lint test

# ── Dev commands ──────────────────────────────────────────────────────────────

dev:
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Like dev but with visible request logs (no hot-reload)
run:
	uv run uvicorn app.main:app --host 0.0.0.0 --port 8000

worker:
	uv run celery -A app.tasks.celery_app worker --loglevel=info

beat:
	uv run celery -A app.tasks.celery_app beat --loglevel=info

# ── Docker services ───────────────────────────────────────────────────────────

services:
	docker compose up -d

stop:
	docker compose down

# ── Database ──────────────────────────────────────────────────────────────────

migrate:
	uv run alembic upgrade head

revision:
	uv run alembic revision --autogenerate -m "$(msg)"

downgrade:
	uv run alembic downgrade -1

# ── Code quality ──────────────────────────────────────────────────────────────

lint:
	uv run ruff check app/ tests/

format:
	uv run ruff format app/ tests/

# ── Tests ─────────────────────────────────────────────────────────────────────

test:
	uv run pytest tests/ -v

test-unit:
	uv run pytest tests/unit/ -v

test-integration:
	uv run pytest tests/integration/ -v

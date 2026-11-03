# Qurylys AI developer shortcuts. See docs/DEV_SETUP.md.
# Port 8000 is often taken on dev machines, so the API runs on 8001 by default.

COMPOSE   := docker compose -f infra/docker-compose.yml
API_PORT  ?= 8001
WEB_PORT  ?= 3000
UV        := cd backend && uv run

.DEFAULT_GOAL := help
.PHONY: help up up-rag down api worker web test test-integration lint typecheck migrate \
        synthetic index-norms research-help

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-18s %s\n", $$1, $$2}'

up: ## Start Postgres + Redis (docker compose, core services)
	$(COMPOSE) up -d

up-rag: ## Start Postgres + Redis + Qdrant (profile rag)
	$(COMPOSE) --profile rag up -d

down: ## Stop local containers (data volumes are kept)
	$(COMPOSE) --profile rag down

api: ## FastAPI with reload on $(API_PORT)
	$(UV) uvicorn qurylys.api.main:app --reload --port $(API_PORT)

worker: ## Celery worker (solo pool: prefork is broken on macOS and 8 GB RAM fits one process)
	$(UV) celery -A qurylys.jobs.celery_app worker --pool=solo --loglevel=info

web: ## Next.js dev server on $(WEB_PORT) against the API on $(API_PORT)
	cd web && NEXT_PUBLIC_API_URL=http://localhost:$(API_PORT) npm run dev -- --port $(WEB_PORT)

test: ## Backend unit tests + web tests (no services needed)
	$(UV) pytest
	cd web && npm test

test-integration: ## Backend integration tests (needs `make up`; Qdrant tests skip without `make up-rag`)
	$(UV) pytest -m integration

lint: ## ruff check + format check, web eslint
	$(UV) ruff check .
	$(UV) ruff format --check .
	cd web && npm run lint

typecheck: ## mypy (backend src) and tsc (web)
	$(UV) mypy src
	cd web && npm run typecheck

migrate: ## Apply Alembic migrations to the configured database
	$(UV) alembic upgrade head

synthetic: ## Regenerate synthetic PDFs + golden sidecars into datasets/synthetic
	$(UV) python scripts/make_synthetic_pdfs.py

index-norms: ## Fetch public norms and (re)build the Qdrant index (needs `make up-rag`; loads the 470 MB E5 model)
	$(UV) python scripts/fetch_norms.py
	$(UV) python scripts/build_index.py --recreate

research-help: ## Show the qurylys-research CLI commands
	$(UV) qurylys-research --help

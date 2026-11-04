# Qurylys AI developer shortcuts. See docs/DEV_SETUP.md.
# Port 8000 is often taken on dev machines, so the API runs on 8001 by default.

COMPOSE   := docker compose -f infra/docker-compose.yml
PROD      := docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod
API_PORT  ?= 8001
WEB_PORT  ?= 3000
UV        := cd backend && uv run

.DEFAULT_GOAL := help
.PHONY: help up up-rag down api worker worker-control worker-heavy beat arch-check dev-all web test test-integration lint typecheck \
        migrate synthetic index-norms research-help prod-build prod-up prod-down prod-ps \
        prod-logs prod-migrate backup restore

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

# Queues: control (sweepers/reconcilers/purge/heartbeat), pipeline (OCR), index (E5), research (LLM batches).
# `celery` is the pre-queue legacy default: drained once after upgrading, then harmless.
ALL_QUEUES   := control,pipeline,index,research,celery
HEAVY_QUEUES := pipeline,index,research

worker: ## Celery worker for ALL queues AND beat (-B) for dev (solo). Prefer worker-control + worker-heavy so OCR/LLM cannot delay recovery
	$(UV) celery -A qurylys.jobs.celery_app worker -B -Q $(ALL_QUEUES) --pool=solo --loglevel=info -n all@%h

worker-control: ## Tiny control worker (-B beat included): sweepers, reconcilers, purge, heartbeat only
	$(UV) celery -A qurylys.jobs.celery_app worker -B -Q control --pool=solo --loglevel=info -n control@%h

worker-heavy: ## Heavy worker: pipeline + index + research queues (pair with worker-control)
	$(UV) celery -A qurylys.jobs.celery_app worker -Q $(HEAVY_QUEUES),celery --pool=solo --loglevel=info -n heavy@%h

beat: ## Celery beat only (prod-style split; pair with a worker started without -B)
	$(UV) celery -A qurylys.jobs.celery_app beat --loglevel=info

dev-all: ## Print the processes a complete dev stack needs (run each in its own terminal)
	@echo "make up-rag   # postgres, redis, qdrant"
	@echo "make migrate"
	@echo "make api      # API on :$(API_PORT)"
	@echo "make worker   # worker + beat, all queues (or: make worker-control + make worker-heavy)"
	@echo "make web      # UI on :$(WEB_PORT)"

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

arch-check: ## Enforce module import boundaries (docs/SYSTEM_ARCHITECTURE.md section 3)
	$(UV) python scripts/check_imports.py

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

# ---- production (single server, docs/DEPLOY.md) ----
prod-build: ## Build backend + web images
	$(PROD) build

prod-up: ## Build, migrate and start the production stack (add PROFILES="--profile llm" for Ollama)
	$(PROD) $(PROFILES) up -d --build
	$(PROD) ps

prod-down: ## Stop the production stack (volumes are kept)
	$(PROD) --profile llm down

prod-ps: ## Service status and health
	$(PROD) ps

prod-logs: ## Follow logs (SERVICE=worker to filter)
	$(PROD) logs -f --tail=200 $(SERVICE)

prod-migrate: ## Re-run alembic upgrade head (take a `make backup` first; see docs/OPERATIONS.md)
	$(PROD) run --rm migrate

backup: ## Postgres + originals + Qdrant snapshots into ./backups (RETENTION_DAYS=14, OFFSITE_CMD=...)
	infra/scripts/backup.sh

restore: ## Restore drill into scratch DB/dir: make restore BACKUP=backups/<ts> (never touches live data)
	@test -n "$(BACKUP)" || (echo "usage: make restore BACKUP=backups/<timestamp>"; exit 2)
	infra/scripts/restore.sh $(BACKUP)

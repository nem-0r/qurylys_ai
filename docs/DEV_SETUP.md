# Local development setup (macOS)

Target machine: MacBook Air M2, 8 GB RAM. Everything runs locally; nothing here needs a hosted
model. Shortcuts for all commands below are in the root `Makefile` (`make help`).

## 1. Prerequisites

```sh
brew install uv node@24 tesseract          # Python tooling, Node 24+, OCR engine
brew install --cask docker                 # or Docker Desktop / OrbStack / Colima
uv --version && node -v && tesseract --version
```

- Python 3.12+ is installed by `uv` on demand (`requires-python = ">=3.12"`).
- Node 24+ is required (`web/package.json` `engines`).
- `brew install tesseract` ships only `eng`/`osd`; Russian and Kazakh data are fetched separately
  (step 4).

## 2. Infrastructure (Docker)

```sh
make up        # postgres:17 + redis:7   (infra/docker-compose.yml, default services)
make up-rag    # same + qdrant v1.15.4   (profile `rag`, only needed for retrieval/assistant)
make down
```

| Service | Port (bound to 127.0.0.1) | Memory limit | Notes |
|---|---|---|---|
| Postgres | 5432 | 512 MB | user/password/db all `qurylys` (dev only) |
| Redis | 6379 | 192 MB | Celery broker, `noeviction`, AOF on |
| Qdrant | 6333 | 512 MB | profile `rag` |
| API (uvicorn) | **8001** | - | 8000 is avoided on purpose (often used by another app) |
| Web (Next.js) | 3000 | - | |

## 3. Backend

```sh
cd backend
uv sync                      # creates .venv; pulls torch + sentence-transformers (large)
make migrate                 # alembic upgrade head
make api                     # http://localhost:8001/docs, /health, /health/ready
make worker                  # second terminal: Celery worker + beat on all queues
# or split so OCR/LLM work cannot delay the sweepers: make worker-control / make worker-heavy
```

`uv sync` installs the full dependency set including PyTorch (about 580 MB in `.venv`). The
embedding model (`intfloat/multilingual-e5-small`, 470 MB) is **not** downloaded until something
embeds text (`make index-norms`, or the assistant calling the norms/document search).

### Why the Celery pool is `solo`

`jobs/celery_app.py` sets `worker_pool="solo"`. The default prefork pool does not initialise its
children correctly on macOS (task tracing fails with "expected 3, got 0"), and one process also fits
the 8 GB budget. Scale by starting more worker processes, not prefork children. Queues: `control` (sweepers, reconcilers, heartbeat), `pipeline` (OCR), `index` (E5), `research` (LLM batches); `make worker` consumes all of them.

## 4. OCR language data

Scanned PDFs go through the Tesseract CLI engine using `kaz+rus+eng`. The engine looks for
`rus.traineddata`, `kaz.traineddata`, `eng.traineddata` in `var/tessdata/` (gitignored) or in the
directory named by `QURYLYS_TESSDATA_DIR`. There is no download script in the repository yet; the
benchmark used the official `tessdata_best` files:

```sh
mkdir -p var/tessdata
for l in rus kaz eng; do
  curl -L -o var/tessdata/$l.traineddata \
    https://github.com/tesseract-ocr/tessdata_best/raw/main/$l.traineddata
done
tesseract --list-langs --tessdata-dir var/tessdata    # eng kaz rus
```

Without these files OCR reports an `ocr_unavailable` stage error and text-layer PDFs still work.
OCR integration tests skip themselves when the data is missing. Details and measured numbers:
`docs/OCR_BENCHMARK.md`.

## 5. Web

```sh
cd web
cp .env.example .env.local     # QURYLYS_API_URL=http://localhost:8001
npm ci
cd .. && make web              # from repo root; server-side proxy to API8001, UI3000
```

Set `NEXT_PUBLIC_USE_MOCKS=true` to run the UI with in-browser synthetic data and no backend;
this client variable requires a rebuild. Browser requests use same-origin `/api/v1/*`.
The Next.js server forwards them to `QURYLYS_API_URL` (default `http://localhost:8001`)
and attaches the server-only `QURYLYS_API_TOKEN` when configured. Use the same token as
the backend and restart Next.js after server environment changes. Never put a token in
`NEXT_PUBLIC_*`. See `web/README.md` for proxy and browser-test details.

## 6. Environment variables

All backend settings use the `QURYLYS_` prefix and can be placed in `backend/.env` (gitignored).

| Variable | Default | Purpose |
|---|---|---|
| `QURYLYS_DATABASE_URL` | `postgresql+psycopg://qurylys:qurylys@localhost:5432/qurylys` | SQLAlchemy URL; also used by Alembic |
| `QURYLYS_REDIS_URL` | `redis://localhost:6379/0` | Celery broker |
| `QURYLYS_CORS_ORIGINS` | `["http://localhost:3000"]` | JSON list of allowed web origins. For direct API clients only; the browser uses the same-origin Next.js proxy |
| `QURYLYS_API_URL` | `http://localhost:8001` | Next.js server-only upstream origin |
| `QURYLYS_API_TOKEN` | unset | Shared backend token; set on both backend and Next.js server, never in browser variables |
| `QURYLYS_STORAGE_ROOT` | `../var/storage` | Original uploads; relative paths resolve against `backend/` |
| `QURYLYS_MAX_UPLOAD_BYTES` | `26214400` (25 MiB) | Upload limit, enforced in middleware and while streaming |
| `QURYLYS_JOB_MAX_ATTEMPTS` | `3` | Total attempts per processing job |
| `QURYLYS_TEST_DB` | `qurylys_test` | Name of the throwaway database the integration tests create and drop on the same Postgres server. Set a different value per concurrent test run |
| `QURYLYS_TESSDATA_DIR` | `var/tessdata` | Tesseract language data directory |
| `QURYLYS_SYNTH_FONT` | system Arial/DejaVu | TrueType font for `make synthetic` (must cover Kazakh letters) |
| `QURYLYS_HOSTED_LLM_ENABLED` | `false` | Hosted LLM calls are opt-in |
| `QURYLYS_HOSTED_LLM_API_KEY` / `_BASE_URL` | unset | OpenAI-compatible endpoint credentials (never commit) |
| `QURYLYS_HOSTED_LLM_BUDGET_USD` | `3.0` | Hard cap enforced by `BudgetGuard` against `llm_call_ledger` |
| `QURYLYS_LLM_PRICES` | `{}` | JSON `{model_id: {input_per_1m, output_per_1m}}`; prices are never hardcoded |
| `QURYLYS_OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama |
| `QURYLYS_CHAT_PROVIDER`, `QURYLYS_CHAT_MODEL_ID` | unset | Assistant model (`ollama` or `openai_compatible`). Unset means `POST /projects/{id}/chat` answers 503 |
| `QURYLYS_CHAT_QDRANT_URL` | `http://localhost:6333` | Qdrant used by the assistant |

## 7. Tests and checks

```sh
make test               # backend unit tests + web vitest (no services)
make test-integration   # needs `make up`; Qdrant tests skip when Qdrant is not running
make lint typecheck
```

Pytest markers: `integration` (Postgres/Redis, and Qdrant when present) and `ollama` (local
Ollama). Both are excluded by default via `addopts`. CI (`.github/workflows/ci.yml`) runs the same
checks with Postgres and Redis service containers, and no Qdrant, Ollama or embedding model.

## 8. Synthetic data, norms, research CLI

```sh
make synthetic        # regenerate datasets/synthetic/*.pdf + *.json (invented data only)
make up-rag && make index-norms   # fetch public norms, embed ~4.6k chunks, upsert to Qdrant
make research-help    # qurylys-research: import-dataset, validate, freeze, run, status, score, analyze, export
```

`make index-norms` downloads the 470 MB embedding model on first use. Measured timings are in
`backend/src/qurylys/retrieval/README.md`.

## 9. Troubleshooting

- `address already in use` on 8001/3000: override with `make api API_PORT=8011` / `make web WEB_PORT=3010`
  (and add the new web origin to `QURYLYS_CORS_ORIGINS`).
- Jobs stay `QUEUED`: the worker is not running (`make worker`) or Redis is down.
- Integration tests fail to connect: run `make up`; the Postgres user must be allowed to
  `CREATE DATABASE` (the default `qurylys` superuser is).


## Local LLM (Ollama)

```bash
brew install ollama
OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 \
OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve
ollama pull qwen3:4b-instruct-2507-q4_K_M   # NOT `qwen3:4b` (thinking variant, see D31)
```

`OLLAMA_CONTEXT_LENGTH` is the only way to set the context window for the OpenAI-compatible
`/v1` route (it ignores per-request `num_ctx`); without it Ollama defaults to 4096 and silently
truncates long prompts. backend/.env: `QURYLYS_CHAT_PROVIDER=ollama`,
`QURYLYS_CHAT_MODEL_ID=qwen3:4b-instruct-2507-q4_K_M`, same for `QURYLYS_EXTRACTION_LLM_*`.

# System Architecture — Qurylys AI

Status: v1, synced with the implemented code (2026-11-04). Where the code and this document disagree, the code wins; sections describing unbuilt parts are marked **Planned**. Source of scope: `docs/requirements/PRODUCT_BRIEF.md`. Decisions: `docs/adr/`, `docs/DECISIONS.md`.

## 1. System context

```mermaid
flowchart LR
  REV[Expert reviewer] -->|upload, review, ask| Q[Qurylys AI]
  RES[Researcher] -->|run experiments, export| Q
  Q -->|local inference| OLL[Ollama runtime]
  Q -->|opt-in, budgeted| HOST[Hosted LLM API]
  Q -->|public norms ingest| NORMS[Open building codes СН/СП РК]
  ANN[Bilingual annotators x2] -->|gold labels| Q
```

## 2. Containers

```mermaid
flowchart TB
  WEB[web: Next.js] -->|REST /api/v1| API[api: FastAPI]
  API --> PG[(PostgreSQL 17)]
  API --> FS[(File storage: local FS → S3)]
  API -->|enqueue| RD[(Redis: Celery broker + heartbeats)]
  RD -->|queue control| WC[worker-control]
  RD -->|queue pipeline| WP[worker-pipeline]
  RD -->|queues index, research| WI[worker-index]
  BEAT[beat] -->|schedules to control| RD
  WC & WP & WI --> PG & FS
  WP --> OLL[Ollama] & HOST[Hosted LLM]
  WI --> OLL & HOST
  WI --> QD[(Qdrant, profile rag)]
  API --> QD
  API -->|agent/chat| OLL & HOST
```

Rules: API never runs OCR/LLM/VLM inline (except the synchronous chat turn, bounded by 6 iterations and 60 s, and the synchronous validation run). There is no SSE yet. Job state lives in PostgreSQL; Redis only transports task messages and holds worker/beat heartbeats and cross-process metric counters.

### Celery queues (review finding #8)

Heavy work must never delay recovery, so tasks are routed to four queues (`jobs/celery_app.py`, `TASK_ROUTES`; every `qurylys.*` task must have an explicit route, enforced by a test):

| Queue | Tasks | Cost | Prod service |
|---|---|---|---|
| `control` | `sweep_stuck_jobs`, `sweep_unindexed_documents`, `purge_idempotency_records`, `research_reconcile`, `heartbeat` (every beat entry is pinned here) | milliseconds, DB only | `worker-control` (256 MB) |
| `pipeline` | `process_document` (PyMuPDF/Tesseract in a supervised child process) | seconds to minutes, up to 3 GB child | `worker-pipeline` (4 GB) |
| `index` | `index_document` (E5 embedding + Qdrant upsert) | seconds, ~1 GB resident | `worker-index` (1.5 GB) |
| `research` | `research_run_batch` (at most 25 model calls per task, re-enqueues itself) | minutes, network/LLM bound | `worker-index` |

All workers use the solo pool: scale a group by starting more containers. Development: `make worker` consumes every queue (plus the legacy `celery` queue, drained once after the upgrade) in one process; `make worker-control` + `make worker-heavy` split it. Beat is a separate process (`make beat`, or `-B` on `worker-control`).

## 3. Backend modules (`backend/src/qurylys/*`)

| Module | Responsibility | Status |
|---|---|---|
| `core` | settings (`QURYLYS_*` env), structlog/JSON logging + Celery hooks, `ApiProblem`, worker/beat heartbeat, Redis metric store | done |
| `db` | engine/session, ORM models (`models`, `research_models`), UUIDv7 ids; Alembic in `backend/alembic` | done |
| `storage` | `Storage` protocol + local FS implementation (sha256, atomic promote, safe keys) | done |
| `projects` | empty package; project routes live in `api/v1/projects.py` | done (in api) |
| `documents` | upload service (size/type/duplicate/idempotency), append-only review service | done |
| `jobs` | job state machine, attempts/leases/sweeper, Celery app, queues and tasks, pipeline runner adapter, child-process isolation | done |
| `document_processing` | PyMuPDF inspection, text blocks + bbox, OCR (Tesseract CLI, preprocessing), pipeline orchestration, table/number parsing | done |
| `extraction` | rule-based RU/KZ contract field extraction and BoQ rows (`rules/`, pure), LLM fallback for fields the rules left `not_found` (`llm/`, jobs started with `methods: ["rule","llm"]`) | done |
| `inference` | `LlmProvider` protocol, `MockLlm`, `OpenAICompatibleLlm` (Ollama and hosted share it), `BudgetGuard`, ledger protocol | done |
| `retrieval` | chunking, `Embedder` (E5, hashing double), Qdrant `norms` + `project_docs` collections with project boundary, project-document indexing (`indexing.py`, `document.index_status`), hybrid dense + BM25, eval | done |
| `evaluation` | pure scoring: normalization, field scores, BoQ matching, aggregation, paired bootstrap, Holm, CSV export | done |
| `research` | datasets, gold, freeze, randomized idempotent runner, scoring stage, analysis, `qurylys-research` CLI | done |
| `agents` | LangChain tool runtime, guarded chat model, runner loop, citation grounding, trace sink; `review_graph/` LangGraph human-in-the-loop review | done |
| `validation` | Decimal BoQ checks, VAT, contract-BoQ comparison, findings with fingerprint carry-over and append-only events | done |
| `api` | routers: projects, documents, jobs, findings, reviews, research, chat; problem+json errors; request id / access log / metrics middleware; `/health*`, `/metrics` | done |

### Module boundaries (enforced)

`backend/scripts/check_imports.py` (`make arch-check`, a CI step) parses every import with `ast` (lazy imports included) and fails on a violation. The rules it encodes:

| Package | May import (besides itself) |
|---|---|
| `core` | nothing internal |
| `db`, `storage`, `evaluation`, `inference` | `core` |
| `document_processing` | `core` (+ `extraction` in `pipeline.py`, the orchestrator; documented exception) |
| `extraction` | `core`, `document_processing` (pdf/tables value types), `inference` (the `llm/` stage). `extraction.rules` and `extraction.models` stay pure: no db, no vendor SDK |
| `retrieval` | `core`, `db`, `inference`, `storage`, `document_processing` |
| `documents` | `core`, `db`, `storage`, `jobs` |
| `validation` | `core`, `db`, `documents`, `extraction` |
| `research` | `core`, `db`, `evaluation`, `inference` (+ `jobs.celery_app` in `tasks.py`) |
| `jobs` | `core`, `db`, `storage`, `inference`, `document_processing`, `documents`, `extraction`, `retrieval` |
| `agents` | `core`, `db`, `documents`, `inference`, `retrieval`, `validation` |
| `api` | every domain package; **no package imports `api`** |

Vendor SDKs: `fastapi`/`starlette` only in `api`; `celery`/`kombu` in `jobs` (and the signal hooks of `core.logging`); `qdrant_client` in `retrieval`, `agents`; `openai`/`anthropic`/`ollama` in `inference`; `langchain*`/`langgraph` in `agents`; `sentence_transformers`/`torch` in `retrieval`. Shared domain errors (`ApiProblem`) live in `core.errors` so services never import `api`. Known gaps are listed with reasons in the script's `EXCEPTIONS` (for example `documents.service` still builds `api.schemas` DTOs, `extraction.llm.resolve` reads the db, `retrieval.indexing` lazily uses `jobs.isolation`) and one allowed package cycle (`documents` <-> `jobs`); a new violation, new cycle or stale exception fails CI.

## 4. Document processing pipeline

```mermaid
sequenceDiagram
  participant U as User
  participant A as API
  participant DB as Postgres
  participant Q as Redis
  participant W as Worker
  U->>A: POST /projects/{id}/documents (PDF)
  A->>A: validate size/type/magic bytes, sha256
  A->>DB: insert document (unique project_id+sha256), job QUEUED (commit)
  A->>Q: enqueue process_document(job_id)
  A-->>U: 202 {document_id, job_id, job}
  Q->>W: deliver (acks_late)
  W->>DB: job → PROCESSING, new job_attempt
  W->>W: inspect → text → OCR (scanned pages) → extract (rules)
  W->>DB: extraction_run + fields + evidence (one tx at the end of the attempt)
  W->>DB: job → COMPLETED | PARTIALLY_COMPLETED | FAILED
  U->>A: GET /documents/{id}/fields
```

Stage names are the `job_stage` enum: `inspect, detect_language, text, ocr, tables, extract, llm, validate, evidence, persist` (`llm` added by migration 0006). The current pipeline emits `inspect`, `text`, `ocr`, `extract` (internal names `text_extraction` and `rules` map to `text` and `extract`) and `llm` for jobs that requested it; BoQ table extraction runs inside the rule stage; the rest are reserved. The table below keeps the full target pipeline; the Status column says what exists.

| # | Stage (enum) | Input → Output | Error contract | Retry | Status |
|---|---|---|---|---|---|
| 1 | Ingestion (API) | multipart file → `document`, stored original | 413, 415, 422, 409, 503 (see API_CONTRACTS error table) | client retries with Idempotency-Key | done |
| 2 | `inspect` | file → page_count, per-page w/h/rotation, `has_text_layer`, encrypted? | corrupt/encrypted/empty → job FAILED (permanent) | none | done |
| 3 | `detect_language` | text → language | - | none | reserved |
| 4 | `text` | page → text blocks with bbox (PyMuPDF) | per-page error recorded, continue | none | done |
| 5 | `ocr` | scanned page (300 dpi render, deskew) → words + bbox + conf (Tesseract kaz+rus+eng) | `ocr_unavailable`, per-page errors → stage error, job PARTIALLY_COMPLETED | none | done |
| 6 | `tables` | blocks/lines → `boq_line` rows with cells and bbox | unparseable → finding `requires_review` | none | done (runs inside the rule stage; synthetic fixtures only) |
| 7 | `extract` | text → `extracted_field[]` via rules; optional `llm` fallback for `not_found` fields (`methods` on the job, ADR-002) | missing field = no row; LLM output is schema-validated, located in the text or flagged `unlocated`, rules always win | none | rules done; LLM fallback done (smoke-tested on synthetic data, see REAL_MODEL_EVAL); VLM planned |
| 8 | `validate` | fields/boq_lines → findings | - | none | done, but **not a job stage**: `POST /projects/{id}/validate` runs it synchronously over the project (`validation_run`) |
| 9 | `evidence` | field value → page + bbox + span | not found → `evidence_status=unlocated` | none | done (inside extract) |
| 10 | `persist` | outputs → rows | transaction rolls back as a unit; fenced by attempt (zombie results discarded) | job-level retry | done |
| 11 | Indexing | page text of the current run → chunks → E5 embeddings → Qdrant `project_docs` | failure sets `document.index_status = failed` + `index_error`; never fails the processing job | Celery retries (3) on the `index` queue; `sweep_unindexed_documents` (every 300 s) re-enqueues unindexed / outdated (`index_version`) / vanished documents | done (norms corpus is built by script) |
| 12 | Review (UI) | field → `field_review` append-only | 409 stale `expected_seq` | - | done |

**Retry policy (implemented):** job-level only. A `TransientPipelineError` moves the job `PROCESSING → RETRYING → QUEUED` and re-publishes it with a 30 s delay, up to `QURYLYS_JOB_MAX_ATTEMPTS` total attempts (default 3); then `FAILED`. Permanent errors and unknown exceptions fail immediately. A worker that dies is recovered by `sweep_stuck_jobs` (lease 2100 s), which Celery beat schedules every `QURYLYS_SWEEPER_INTERVAL_S` (60 s) on the `control` queue (see Recovery below).

Partial failure policy: per-stage errors recorded by the pipeline (for example OCR unavailable) yield `PARTIALLY_COMPLETED` with the error stored per stage; successful outputs are kept. Retry exhaustion yields `FAILED`, not `PARTIALLY_COMPLETED`.

### Job state machine

```mermaid
stateDiagram-v2
  [*] --> PENDING
  PENDING --> QUEUED: enqueued
  QUEUED --> PROCESSING: worker claims
  PROCESSING --> COMPLETED
  PROCESSING --> PARTIALLY_COMPLETED
  PROCESSING --> RETRYING: transient error
  RETRYING --> QUEUED
  RETRYING --> PROCESSING: claimed directly
  RETRYING --> FAILED: attempts exhausted
  PROCESSING --> FAILED: permanent error
  PENDING --> FAILED
  PENDING --> CANCELLED
  QUEUED --> CANCELLED
  RETRYING --> CANCELLED
  PROCESSING --> CANCELLED: cancel_requested honoured at stage boundary
```

### Recovery (what repairs what)

Beat (exactly one instance) schedules, all on the `control` queue: `sweep_stuck_jobs` every 60 s (republishes `QUEUED` jobs older than 5 min whose message was lost; reclaims `PROCESSING` jobs whose attempt lease expired, then retries or fails them by `QURYLYS_JOB_MAX_ATTEMPTS`), `sweep_unindexed_documents` every 300 s (re-enqueues indexing; samples Qdrant counts of indexed documents), `purge_idempotency_records` hourly, `research_reconcile` every 120 s (republishes `in_progress` research runs whose continuation message was lost) and `heartbeat` every 30 s. Every sweeper logs its counts (`sweeper.run republished/reclaimed/failed`, `task.finished`) and updates `qurylys_sweeper_*` metrics. Because the sweepers live on their own queue and worker, a long OCR or LLM task cannot delay them.

Transitions are enforced in `jobs/state.py` by a single `transition(session, job_id, to, guard=...)` function using `UPDATE ... WHERE status IN (allowed_from)`; 0 rows updated → illegal/concurrent transition.

## 5. Inference abstraction (`qurylys.inference`)

```python
class LlmProvider(Protocol):            # inference/base.py
    config: ModelConfig                  # provider, model_id, temperature, max_output_tokens, timeout_s
    is_hosted: bool
    def complete_structured(self, request: StructuredRequest) -> LlmResponse: ...

class LedgerWriter(Protocol):
    def record(self, entry: LedgerEntry) -> None: ...
    def hosted_spend_usd(self) -> Decimal: ...   # read by BudgetGuard

class Embedder(Protocol):               # retrieval/embedder.py
    model_id: str; dim: int
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...

class OcrEngine(Protocol):              # document_processing/ocr/base.py
    ...                                  # TesseractCli is the only engine
```

Local vision input support is **partial**: `document_processing.vision` renders bounded PDF
regions, and `inference.vision.LocalVisionProvider` sends versioned inline-PNG requests through
the existing ledger guard to numeric loopback endpoints only (no proxy/redirect/schema retry).
Product missing-field extraction/publication and real-model execution remain pending; there
is no job wiring or Path B runner. See [LOCAL_VISION_PROTOCOL.md](LOCAL_VISION_PROTOCOL.md).

Adapters: `MockLlm` (deterministic, default in tests) and `OpenAICompatibleLlm`, which serves both local Ollama and hosted OpenAI-compatible endpoints (there is no separate `OllamaLlm`/`HostedLlm` class). Every hosted call passes through `BudgetGuard`, which records **every attempt** (all purposes: extraction, research, chat, embedding) in `llm_call_ledger` and refuses when cumulative hosted cost plus reservations of in-flight attempts would exceed `QURYLYS_HOSTED_LLM_BUDGET_USD` (default 3 USD, the pilot gate; the owner raises it explicitly). LangChain model objects are wrapped by `agents.guard.GuardedChat`, so chat calls go through the same guard and ledger. Prices come from `QURYLYS_LLM_PRICES`, never from code. Reservations are rows in `llm_budget_reservation` taken under an advisory lock, so API and all worker processes share one cap; an expired reservation (crashed process) is ignored.

**Token budgets.** No tokenizer is bundled; tokens are estimated from characters with ratios measured on the local model (`inference/budget.py`): context fitting assumes 1.2 chars/token (`estimate_tokens_fit`), cost reservations assume 1.0 chars/token times a 1.25 safety factor (`estimate_tokens_upper`), plus a surcharge per non-BMP character and 64 tokens of message overhead. The serving window is `QURYLYS_LLM_CONTEXT_TOKENS` (default 8192; set it to the real `num_ctx`); the OpenAI-compatible adapter raises `context_truncated` when the reported `prompt_tokens` reach 95% of the window (Ollama truncates silently otherwise). The extraction fallback caps its input by `QURYLYS_EXTRACTION_LLM_MAX_CHARS` and a token estimate, and its output by `QURYLYS_EXTRACTION_LLM_MAX_OUTPUT_TOKENS`. Model confidence, if returned, is stored as `uncalibrated_confidence` only.

## 6. AI assistant (LangChain tools)

```mermaid
sequenceDiagram
  participant U as User
  participant API
  participant AG as Agent (LangChain)
  participant LLM
  participant T as Tool layer
  U->>API: POST /projects/{id}/chat
  API->>AG: question + project_id (server-bound, not from model)
  AG->>LLM: messages + tool specs
  LLM-->>AG: tool_call(search_documents, {query})
  AG->>T: execute with project_id injected; validate args (Pydantic)
  T-->>AG: structured result + evidence refs
  AG->>API: tool trace entry (optional JSONL sink; no tool_execution table)
  AG->>LLM: tool result (marked as untrusted data)
  LLM-->>AG: final answer with citations
  AG->>AG: citation check: every cited chunk/field id exists in tool results
  API-->>U: answer + tool trace + sources
```

Tools (all read-only): `search_documents`, `search_norms`, `get_document_metadata`, `get_extracted_fields`, `retrieve_source_evidence`, `calculate_boq_line` (Decimal), `list_findings`. Tool results are wrapped as `untrusted_data`. Limits: 6 model iterations, 12 tool calls, 60 s total per turn. Tools planned but not built: `get_document_page`, `validate_contract_amount`, `compare_contract_and_boq` (the `validation` module exists; the tools are not wired). `search_documents` searches the project's own documents through the `project_docs` collection (a missing collection is reported as "not indexed", not as "no match"). The model is configured by `QURYLYS_CHAT_PROVIDER`/`QURYLYS_CHAT_MODEL_ID`; unset means the endpoint answers 503.

## 7. LangGraph review workflow (implemented)

Code: `agents/review_graph/` (ADR-007), API `POST /projects/{id}/reviews`, `GET /reviews/{session_id}`, `POST /reviews/{session_id}/resume`, `POST /reviews/{session_id}/recover`.

```mermaid
stateDiagram-v2
  [*] --> load_project_data
  load_project_data --> run_deterministic_checks
  run_deterministic_checks --> collect_unresolved
  collect_unresolved --> generate_report: nothing open / failed run
  collect_unresolved --> targeted_model_analysis: eligible category & model allowed
  collect_unresolved --> human_review: otherwise
  targeted_model_analysis --> human_review
  human_review --> apply_decision: interrupt() resumed with decision
  apply_decision --> revalidate
  apply_decision --> collect_unresolved: decision rejected (same item shown again)
  revalidate --> collect_unresolved
  generate_report --> [*]
```

State holds ids and counts only (no document payloads). Checkpointer: `PostgresSaver` in its own schema `langgraph_checkpoints` (same PostgreSQL); `thread_id` = review session id. One finding per interrupt. A session that died inside a node is reported as `stalled` and continued with `/recover`; a per-session lock prevents concurrent resumes (409 `review-in-progress`). Numbers are only judged by the deterministic validation service; the optional model step (never for arithmetic) produces a labelled suggestion and never applies a decision. There is no separate verifier model pass.

## 8. Idempotency

- `processing_job.id` (UUIDv7) is the Celery task argument; Celery `task_id = job_id` so duplicate enqueue is visible.
- Celery: `acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`; Redis `visibility_timeout` (3600 s) > max task runtime (hard time limit 1800 s) to limit spurious redelivery.
- On delivery the worker does a conditional claim (`QUEUED|RETRYING → PROCESSING`); if 0 rows, the message is a duplicate → ack and exit.
- Each claim creates `job_attempt(job_id, attempt_no)` unique with a lease; result writes are fenced on "my attempt is still the latest running one", so a zombie worker cannot overwrite a newer attempt.
- Outputs keyed by `extraction_run(job_attempt_id)`; a retry creates a new run, the job points to its `current_run_id` → no duplicate "current" fields.
- Research: `model_call` unique `(experiment_run_id, sample_variant_id, repetition_index)`; all calls are pre-inserted as `pending` when the run is created, then `started` and `terminal` → redelivery skips completed calls, never deduplicates intentional repetitions.
- Uploads: `Idempotency-Key` header (stored request hash + response, replayed verbatim) + unique `(project_id, sha256)`. Process/reprocess: at most one active job per document (partial unique index).

## 9. Observability

Implemented (details and alerts in `docs/OPERATIONS.md`):

- **Logs**: `core.logging.configure_logging()` runs at API import and in Celery (`setup_logging`, `beat_init`, `worker_process_init`); structlog and stdlib (uvicorn, celery) records are one JSON object per line (`QURYLYS_LOG_JSON=1`). Bound fields: `request_id, job_id, document_id, project_id, run_id, celery_task_id, celery_task`. Secret-looking keys are redacted; document text, extracted values, prompts and keys are never logged. The request id is generated or accepted by the outermost middleware (`X-Request-ID`), copied into Celery message headers at publish and rebound in the worker (`task_prerun`), so one id follows request, job and model call. Each task ends with a `task.finished` line (runtime, state, small results such as sweeper counts); tasks bind `job_id/document_id/project_id` or `document_id/run_id` themselves. Per-stage timings are also stored on `job_attempt.stage_timings`.
- **Liveness**: every worker process runs a heartbeat thread writing `qurylys:heartbeat:worker:<host>` (TTL 60 s, with its queue list); beat is proven end to end by the `heartbeat` task it schedules on `control` (`qurylys:heartbeat:beat`, TTL 150 s). `/health/ready` adds `workers` (`ok`, `missing`, `missing_queues:...`) and `beat` (`ok`, `missing`): HTTP 200 with status `degraded` by default, HTTP 503 when `QURYLYS_HEALTH_REQUIRE_WORKERS=1` (set in the prod compose). Database, Redis and a loading/failed embedder are always 503.
- **Metrics**: `GET /metrics` (Prometheus, internal network only, not routed by Caddy; `QURYLYS_METRICS_ENABLED=0` disables). HTTP requests/latency by route template; jobs by status, oldest queued job age, index status counts, LLM calls/tokens/cost by purpose and outcome, budget refusals (grouped queries over the append-only ledger, cached 15 s); queue depth per queue; worker/beat heartbeat ages; worker-side counters and histograms kept in Redis (`qurylys_job_runs_total`, `qurylys_job_stage_seconds`, `qurylys_sweeper_*`, `qurylys_celery_task_seconds`).

Later: OpenTelemetry traces, a bundled Prometheus + Grafana compose profile.

## 10. Security summary

| Threat | Control |
|---|---|
| Malicious/oversized PDF | size limit, magic-byte check, PyMuPDF in worker with page limit & time limit, no JS/embedded file execution |
| Path traversal | storage keys = `{project_id}/{document_id}/original.pdf`, never user filenames |
| Prompt injection in documents | document text passed as delimited data; system prompt states data is untrusted; tools are read-only, project_id injected server-side; outputs schema-validated |
| Unauthorized access | single-tenant bearer token (`QURYLYS_API_TOKEN`) on `/api/*`; in production Caddy adds basic auth and injects the token; Docker ports bound to 127.0.0.1; no per-project authz (see `docs/SECURITY_HARDENING.md`); every query scoped by project_id for future authz |
| Data leakage to vendors | hosted providers off by default; per-project `allow_hosted` flag; research datasets record permission |
| Cost overrun | BudgetGuard hard cap, per-call cost recorded |
| Secrets | env vars, `SecretStr`, `.env` gitignored |

## 11. Memory envelope (MacBook Air M2, 8 GB)

| Process | Budget | Notes |
|---|---|---|
| macOS + IDE + browser | ~3.5 GB | baseline |
| Postgres | 512 MB | compose `mem_limit` |
| Redis | 192 MB | `maxmemory 128mb` |
| API + worker (Python, concurrency=1) | ~400 MB | PyMuPDF renders page-by-page |
| Next.js dev | ~500 MB | stop when profiling models |
| Qdrant (rag profile) | 512 MB | only W3+ |
| Ollama Qwen3-VL 2B (Q4) | ~2–2.5 GB | `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `keep_alive` short; image max side 1024 px |
| PaddleOCR (if chosen) | ~0.5–1 GB | load lazily in worker |

Not simultaneously: VLM + PaddleOCR + Next dev. Measured numbers replace these estimates in `docs/benchmarks/` once profiled.

## 12. Armeta-comparable capabilities

| Capability | Where | Approach |
|---|---|---|
| Package completeness check | **Later** (BP-11), not in v1 | would need a checklist template source; out of the validation v1 rule set |
| Norms compliance Q&A | `retrieval` (`norms` collection) + `search_norms` tool | RAG over 5 public СП РК/НДЦС РК documents (4632 chunks), clause-level citations; retrieval quality measured on a small set (see retrieval README) |
| Seal/signature presence | **Later** (BP-11); `document_processing` CV stage | OpenCV candidate regions → VLM yes/no; presence only, never authenticity |
| Extractor/verifier agents | LangGraph review (`targeted_model_analysis`) | optional labelled model suggestion; a human decides every finding |
| Our differentiators | `evaluation`, `research` | published per-field accuracy with CIs; RU/KZ/mixed robustness; bbox-grounded evidence |

## 13. Future scaling points

- vLLM: implements `LlmProvider` via its OpenAI-compatible endpoint on a GPU host; no domain change.
- Ray: replace Celery fan-out for research batches / OCR at scale behind the same `jobs` interface.
- S3/MinIO: second `FileStore` implementation.
- Fine-tuning: only after baseline accuracy is measured on the frozen held-out set.

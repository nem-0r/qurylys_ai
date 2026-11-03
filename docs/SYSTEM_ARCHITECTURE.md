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
  API -->|enqueue| RD[(Redis: Celery broker)]
  RD --> WK[worker: Celery]
  WK --> PG & FS
  WK --> OLL[Ollama] & HOST[Hosted LLM]
  WK --> QD[(Qdrant, profile rag)]
  API --> QD
  API -->|agent/chat| OLL & HOST
```

Rules: API never runs OCR/LLM/VLM inline (except the synchronous chat turn, bounded by 6 iterations and 60 s). There is no SSE yet. Job state lives in PostgreSQL; Redis only transports task messages.

## 3. Backend modules (`backend/src/qurylys/*`)

| Module | Responsibility | Status |
|---|---|---|
| `core` | settings (`QURYLYS_*` env) | done |
| `db` | engine/session, ORM models (`models`, `research_models`), UUIDv7 ids; Alembic in `backend/alembic` | done |
| `storage` | `Storage` protocol + local FS implementation (sha256, atomic promote, safe keys) | done |
| `projects` | empty package; project routes live in `api/v1/projects.py` | done (in api) |
| `documents` | upload service (size/type/duplicate/idempotency), append-only review service | done |
| `jobs` | job state machine, attempts/leases/sweeper, Celery app and tasks, pipeline runner adapter | done |
| `document_processing` | PyMuPDF inspection, text blocks + bbox, OCR (Tesseract CLI, preprocessing), pipeline orchestration, table/number parsing helpers | done (tables: in progress) |
| `extraction` | rule-based RU/KZ contract field extraction and normalization | done |
| `inference` | `LlmProvider` protocol, `MockLlm`, `OpenAICompatibleLlm` (Ollama and hosted share it), `BudgetGuard`, ledger protocol | done |
| `retrieval` | chunking, `Embedder` (E5, hashing double), Qdrant index with project boundary, eval | done |
| `evaluation` | pure scoring: normalization, field scores, BoQ matching, aggregation, paired bootstrap, Holm, CSV export | done |
| `research` | datasets, gold, freeze, randomized idempotent runner, scoring stage, analysis, `qurylys-research` CLI | done |
| `agents` | LangChain tool runtime, guarded chat model, runner loop, citation grounding, trace sink | in progress (uncommitted) |
| `validation` | Decimal BoQ checks, contract-BoQ comparison, findings | **Planned** (package empty) |
| LangGraph review graph | human-in-the-loop review | **Planned** (dependencies only) |
| `api` | routers: projects, documents, jobs, research, chat; problem+json errors; upload-size middleware | done |

Constraints: no module imports `api`; `evaluation` and rule-based `extraction` are pure (no I/O) → trivially unit-testable; vendor SDKs (`ollama`, `openai`, `anthropic`, `paddleocr`, `qdrant_client`, `langchain*`) imported only inside `inference`, `retrieval`, `agents` adapters.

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

Stage names are the `job_stage` enum: `inspect, detect_language, text, ocr, tables, extract, validate, evidence, persist`. Only `inspect`, `text`, `ocr`, `extract` are emitted by the current pipeline (internal names `text_extraction` and `rules` map to `text` and `extract`); the rest are reserved. The table below keeps the full target pipeline; the Status column says what exists.

| # | Stage (enum) | Input → Output | Error contract | Retry | Status |
|---|---|---|---|---|---|
| 1 | Ingestion (API) | multipart file → `document`, stored original | 413, 415, 422, 409, 503 (see API_CONTRACTS error table) | client retries with Idempotency-Key | done |
| 2 | `inspect` | file → page_count, per-page w/h/rotation, `has_text_layer`, encrypted? | corrupt/encrypted/empty → job FAILED (permanent) | none | done |
| 3 | `detect_language` | text → language | - | none | reserved |
| 4 | `text` | page → text blocks with bbox (PyMuPDF) | per-page error recorded, continue | none | done |
| 5 | `ocr` | scanned page (300 dpi render, deskew) → words + bbox + conf (Tesseract kaz+rus+eng) | `ocr_unavailable`, per-page errors → stage error, job PARTIALLY_COMPLETED | none | done |
| 6 | `tables` | blocks/lines → BoQ rows/cells | unparseable → finding `requires_review` | none | in progress (helpers only) |
| 7 | `extract` | text → `extracted_field[]` via rules | missing field = no row | none; LLM stage not in the job pipeline | rules done; LLM/VLM planned |
| 8 | `validate` | fields/boq_lines → findings | - | none | planned |
| 9 | `evidence` | field value → page + bbox + span | not found → `evidence_status=unlocated` | none | done (inside extract) |
| 10 | `persist` | outputs → rows | transaction rolls back as a unit; fenced by attempt (zombie results discarded) | job-level retry | done |
| 11 | Indexing | approved text → chunks → embeddings → Qdrant | - | - | norms corpus indexed by script; project documents not yet indexed by the pipeline |
| 12 | Review (UI) | field → `field_review` append-only | 409 stale `expected_seq` | - | done |

**Retry policy (implemented):** job-level only. A `TransientPipelineError` moves the job `PROCESSING → RETRYING → QUEUED` and re-publishes it with a 30 s delay, up to `QURYLYS_JOB_MAX_ATTEMPTS` total attempts (default 3); then `FAILED`. Permanent errors and unknown exceptions fail immediately. A worker that dies is recovered by `sweep_stuck_jobs` (lease 2100 s, Celery task that must be scheduled; it is not scheduled by default).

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

`VisionProvider` (VLM region extraction) is **Planned**; no code exists.

Adapters: `MockLlm` (deterministic, default in tests) and `OpenAICompatibleLlm`, which serves both local Ollama and hosted OpenAI-compatible endpoints (there is no separate `OllamaLlm`/`HostedLlm` class). Every hosted call passes through `BudgetGuard`, which records **every attempt** (all purposes: extraction, research, chat, embedding) in `llm_call_ledger` and refuses when cumulative hosted cost plus reservations of in-flight attempts would exceed `QURYLYS_HOSTED_LLM_BUDGET_USD` (default 3 USD, the pilot gate; the owner raises it explicitly). LangChain model objects are wrapped by `agents.guard.GuardedChat`, so chat calls go through the same guard and ledger. Prices come from `QURYLYS_LLM_PRICES`, never from code. Model confidence, if returned, is stored as `uncalibrated_confidence` only.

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

Tools (all read-only): `search_documents`, `search_norms`, `get_document_metadata`, `get_extracted_fields`, `retrieve_source_evidence`, `calculate_boq_line` (Decimal), `list_findings`. Tool results are wrapped as `untrusted_data`. Limits: 6 model iterations, 12 tool calls, 60 s total per turn. Tools planned but not built: `get_document_page`, `validate_contract_amount`, `compare_contract_and_boq` (need the `validation` module). The model is configured by `QURYLYS_CHAT_PROVIDER`/`QURYLYS_CHAT_MODEL_ID`; unset means the endpoint answers 503.

## 7. LangGraph review workflow (Planned)

> Not implemented: `langgraph` and `langgraph-checkpoint-postgres` are installed (ADR-007) but no graph code exists. The design below is the target.

```mermaid
stateDiagram-v2
  [*] --> load_data
  load_data --> deterministic_checks
  deterministic_checks --> triage
  triage --> targeted_model_analysis: unresolved & model allowed
  triage --> human_review: unresolved & model not allowed
  triage --> report: nothing unresolved
  targeted_model_analysis --> verifier
  verifier --> revalidate
  revalidate --> human_review: still disputed
  revalidate --> report: resolved
  human_review --> revalidate: interrupt() → resume with decision
  report --> [*]
```

State: `{project_id, finding_ids, proposals[], decisions[], iteration}`. Checkpointer: `PostgresSaver` (same Postgres). `human_review` uses `interrupt()`; API `POST /reviews/{thread_id}/resume` resumes. `verifier` is a second model pass (extractor/verifier pattern) — its disagreement routes to human, never auto-accepts.

## 8. Idempotency

- `processing_job.id` (UUIDv7) is the Celery task argument; Celery `task_id = job_id` so duplicate enqueue is visible.
- Celery: `acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`; Redis `visibility_timeout` (3600 s) > max task runtime (hard time limit 1800 s) to limit spurious redelivery.
- On delivery the worker does a conditional claim (`QUEUED|RETRYING → PROCESSING`); if 0 rows, the message is a duplicate → ack and exit.
- Each claim creates `job_attempt(job_id, attempt_no)` unique with a lease; result writes are fenced on "my attempt is still the latest running one", so a zombie worker cannot overwrite a newer attempt.
- Outputs keyed by `extraction_run(job_attempt_id)`; a retry creates a new run, the job points to its `current_run_id` → no duplicate "current" fields.
- Research: `model_call` unique `(experiment_run_id, sample_variant_id, repetition_index)`; all calls are pre-inserted as `pending` when the run is created, then `started` and `terminal` → redelivery skips completed calls, never deduplicates intentional repetitions.
- Uploads: `Idempotency-Key` header (stored request hash + response, replayed verbatim) + unique `(project_id, sha256)`. Process/reprocess: at most one active job per document (partial unique index).

## 9. Observability

structlog JSON, contextvars bound per request/task: `request_id, project_id, document_id, job_id, attempt_no, extraction_run_id, experiment_run_id, model_call_id, provider, model_id, stage, duration_ms, error_category`. Never log document text, extracted values, prompts, or keys (values only at DEBUG in dev with explicit flag). Per-stage timings also persisted on `job_attempt.stage_timings` for later analysis. Later: OpenTelemetry traces, Prometheus metrics.

## 10. Security summary

| Threat | Control |
|---|---|
| Malicious/oversized PDF | size limit, magic-byte check, PyMuPDF in worker with page limit & time limit, no JS/embedded file execution |
| Path traversal | storage keys = `{project_id}/{document_id}/original.pdf`, never user filenames |
| Prompt injection in documents | document text passed as delimited data; system prompt states data is untrusted; tools are read-only, project_id injected server-side; outputs schema-validated |
| Unauthorized access | single-user MVP; Docker ports bound to 127.0.0.1 (uvicorn is started on the loopback by default); documented "not safe for public exposure"; every query scoped by project_id for future authz |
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
| Extractor/verifier agents | LangGraph review (Planned) | second-pass verification, human on disagreement |
| Our differentiators | `evaluation`, `research` | published per-field accuracy with CIs; RU/KZ/mixed robustness; bbox-grounded evidence |

## 13. Future scaling points

- vLLM: implements `LlmProvider` via its OpenAI-compatible endpoint on a GPU host; no domain change.
- Ray: replace Celery fan-out for research batches / OCR at scale behind the same `jobs` interface.
- S3/MinIO: second `FileStore` implementation.
- Fine-tuning: only after baseline accuracy is measured on the frozen held-out set.

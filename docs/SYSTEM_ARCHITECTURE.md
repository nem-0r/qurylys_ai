# System Architecture — Qurylys AI

Status: Draft v1 (2026-11-03). Source of scope: `docs/requirements/PRODUCT_BRIEF.md`. Decisions: `docs/adr/`.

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

Rules: API never runs OCR/LLM/VLM inline (except chat streaming, which is bounded by a timeout). Job state lives in PostgreSQL; Redis only transports task messages.

## 3. Backend modules (`backend/src/qurylys/*`)

| Module | Responsibility | May depend on |
|---|---|---|
| `core` | settings, logging, ids, clock, errors | — |
| `db` | engine, session, Base, migrations | core |
| `storage` | `FileStore` protocol: local, S3 later; content hashing | core |
| `projects` | project CRUD | db |
| `documents` | upload, dedupe, pages metadata | db, storage, projects |
| `jobs` | job/attempt state machine, Celery app | db |
| `inference` | provider protocols + adapters (mock, ollama, hosted), budget guard | core |
| `extraction` | rule extractors, LLM extractors, Pydantic field schemas, normalization | inference, core |
| `processing` | pipeline stages orchestration (worker side) | documents, extraction, validation, storage, jobs, inference |
| `validation` | Decimal BoQ checks, contract↔BoQ comparison, findings | db (reads extracted data) |
| `retrieval` | chunking, embeddings, Qdrant index/search | inference, db |
| `agents` | LangChain tools, LangGraph review graph | retrieval, validation, documents, extraction (read APIs only) |
| `evaluation` | normalization-for-scoring, metrics, bootstrap | core (pure functions, no db) |
| `research` | datasets, gold labels, configs, runner | evaluation, extraction, inference, db, jobs |
| `api` | HTTP routers, request/response schemas | all application modules (never their internals) |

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
  A->>DB: insert document (unique project_id+sha256), job PENDING
  A->>Q: enqueue process_document(job_id)
  A-->>U: 202 {document_id, job_id}
  Q->>W: deliver (acks_late)
  W->>DB: job → PROCESSING, new job_attempt
  W->>W: inspect → classify → text → OCR? → tables → extract → validate → evidence
  W->>DB: extraction_run + fields + evidence + findings (one tx per stage output)
  W->>DB: job → COMPLETED | PARTIALLY_COMPLETED | FAILED
  U->>A: GET /documents/{id}/fields
```

| # | Stage | Input → Output | Error contract | Retry | Metric | Tests |
|---|---|---|---|---|---|---|
| 1 | Ingestion (API) | multipart file → `document`, stored original | 413 too large, 415 type, 409 duplicate, 500 storage | client retries with Idempotency-Key | `ingest_ms` | API tests: empty, corrupt, oversize, duplicate |
| 2 | Inspection | file → page_count, per-page w/h/rotation, `has_text_layer`, encrypted? | `CorruptPdf`, `EncryptedPdf` → FAILED (no retry) | none (deterministic) | `inspect_ms` | fixtures: rotated, scanned, encrypted |
| 3 | Classification | first-pages text → `doc_type` contract/boq/other + method | unknown → `other`, flagged | none | `classify_ms` | keyword fixtures RU/KZ |
| 4 | Text extraction | page → text blocks with bbox (PyMuPDF `get_text("dict")`) | per-page error recorded, continue | none | `text_ms/page` | bbox vs known fixture |
| 5 | OCR fallback (W3) | rendered page/region (controlled DPI) → words+bbox+conf | engine error → page marked `ocr_failed`, continue | 2× transient | `ocr_ms/page`, CER on labeled set | mock engine unit; real engine integration |
| 6 | Layout/table (W3) | blocks/lines → BoQ rows/cells | unparseable table → finding `requires_review` | none | `table_ms`, cell accuracy | golden BoQ fixtures |
| 7 | Structured extraction | text/rows → `extracted_field[]` via rules, then LLM for unresolved | invalid JSON → field missing + `parse_error` stored | LLM: 2× on timeout/5xx, not on invalid output | `llm_ms`, tokens, cost | mock provider, invalid-JSON fixtures |
| 8 | Deterministic validation | fields/boq_lines → `validation_finding[]` | rule exception → finding `rule_error` | none | `validate_ms` | Decimal arithmetic table tests |
| 9 | Evidence association | field value → page + bbox + span | not found → field `evidence_status=unlocated` | none | located-rate | coordinate conversion tests |
| 10 | Persistence | stage outputs → rows | tx rollback per stage; earlier stages kept | job-level retry | — | integration w/ Postgres |
| 11 | Indexing (W3) | approved text → chunks → embeddings → Qdrant | index failure doesn't fail job (PARTIAL) | 3× backoff | `embed_ms`, chunks | retrieval eval set |
| 12 | Review (UI) | field → `field_review` append-only | — | — | review latency | API tests |

Partial failure policy: any stage after 4 failing yields `PARTIALLY_COMPLETED` with stored error per stage; successful outputs are never discarded.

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
  PROCESSING --> FAILED: permanent error / max attempts
  PENDING --> CANCELLED
  QUEUED --> CANCELLED
  RETRYING --> CANCELLED
```

Transitions are enforced in `jobs` by a single `transition(job, to)` function using `UPDATE ... WHERE status IN (allowed_from)`; 0 rows updated → illegal/concurrent transition.

## 5. Inference abstraction (`qurylys.inference`)

```python
class LlmProvider(Protocol):
    info: ModelInfo  # provider, model_id, model_version, params
    def extract(self, *, schema: type[BaseModel], system: str, text: str,
                prompt_version: str, timeout_s: float) -> ExtractionResult: ...
    # ExtractionResult: raw_text, parsed: dict|None, parse_status, latency_ms,
    #                   input_tokens, output_tokens, cost_usd, request_id
    def chat(self, *, messages: list[Message], tools: list[ToolSpec] | None,
             timeout_s: float) -> ChatResult: ...

class VisionProvider(Protocol):
    info: ModelInfo
    def extract_region(self, *, image: bytes, schema: type[BaseModel], instruction: str,
                       max_side_px: int, timeout_s: float) -> ExtractionResult: ...

class OcrEngine(Protocol):
    name: str
    def recognize(self, *, image: bytes, languages: Sequence[str]) -> list[OcrWord]:  # text, bbox_px, conf
        ...

class Embedder(Protocol):
    model_id: str; dim: int
    def embed(self, texts: Sequence[str], *, kind: Literal["query", "passage"]) -> list[list[float]]: ...
```

Adapters: `MockLlm` (deterministic fixtures, default in tests), `OllamaLlm`, `HostedLlm` (one vendor first). Every hosted call passes through `BudgetGuard.reserve(estimated_cost)` → refuses when cumulative `model_call.cost_usd + reservations > QURYLYS_HOSTED_LLM_BUDGET_USD`. Model confidence, if returned, is stored as `uncalibrated_confidence` only.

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
  AG->>API: record tool_execution row
  AG->>LLM: tool result (marked as untrusted data)
  LLM-->>AG: final answer with citations
  AG->>AG: citation check: every cited chunk/field id exists in tool results
  API-->>U: answer + tool trace + sources
```

Tools (read-only except none): `search_documents`, `get_document_metadata`, `get_extracted_fields`, `get_document_page`, `calculate_boq_line` (Decimal), `validate_contract_amount`, `compare_contract_and_boq`, `retrieve_source_evidence`, `search_norms` (W3+). Max 6 tool iterations, 60 s total budget.

## 7. LangGraph review workflow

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
- Each claim creates `job_attempt(job_id, attempt_no)` unique → attempt numbering is race-free.
- Outputs keyed by `extraction_run(job_attempt_id)`; a retry creates a new run, the job points to its `current_run_id` → no duplicate "current" fields.
- Research: `model_call` unique `(experiment_run_id, sample_variant_id, repetition_index)`; insert-before-call with status `pending`, update after → redelivery skips completed calls, never deduplicates intentional repetitions.
- Uploads: `Idempotency-Key` header + unique `(project_id, sha256)`.

## 9. Observability

structlog JSON, contextvars bound per request/task: `request_id, project_id, document_id, job_id, attempt_no, extraction_run_id, experiment_run_id, model_call_id, provider, model_id, stage, duration_ms, error_category`. Never log document text, extracted values, prompts, or keys (values only at DEBUG in dev with explicit flag). Per-stage timings also persisted on `job_attempt.stage_timings` for later analysis. Later: OpenTelemetry traces, Prometheus metrics.

## 10. Security summary

| Threat | Control |
|---|---|
| Malicious/oversized PDF | size limit, magic-byte check, PyMuPDF in worker with page limit & time limit, no JS/embedded file execution |
| Path traversal | storage keys = `{project_id}/{document_id}/original.pdf`, never user filenames |
| Prompt injection in documents | document text passed as delimited data; system prompt states data is untrusted; tools are read-only, project_id injected server-side; outputs schema-validated |
| Unauthorized access | single-user MVP, bind 127.0.0.1, documented "not safe for public exposure"; every query scoped by project_id for future authz |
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
| Package completeness check | `validation` rule set | required doc types per project template, deterministic |
| Norms compliance Q&A | `retrieval` (`norms` collection) + `search_norms` tool | RAG over a few public СН/СП РК documents, clause-level citations |
| Seal/signature presence | `processing` CV stage (W3) | OpenCV candidate regions → VLM yes/no; presence only, never authenticity |
| Extractor/verifier agents | LangGraph review | second-pass verification, human on disagreement |
| Our differentiators | `evaluation`, `research` | published per-field accuracy with CIs; RU/KZ/mixed robustness; bbox-grounded evidence |

## 13. Future scaling points

- vLLM: implements `LlmProvider` via its OpenAI-compatible endpoint on a GPU host; no domain change.
- Ray: replace Celery fan-out for research batches / OCR at scale behind the same `jobs` interface.
- S3/MinIO: second `FileStore` implementation.
- Fine-tuning: only after baseline accuracy is measured on the frozen held-out set.

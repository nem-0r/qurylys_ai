# Qurylys AI

Bilingual (Russian / Kazakh) construction-document intelligence and research platform.
It extracts fields from construction contracts and bills of quantities (BoQ), shows every value
next to its source location in the PDF, lets a reviewer approve or correct values in an append-only
history, and includes a pre-registered research pipeline that measures how document language and
terminology affect LLM extraction accuracy.

> **What this is not.** Qurylys is an AI-assisted workbench, not a certified expert review. It does
> not decide legality, authenticity of seals or signatures, or permitting outcomes. A human stays
> responsible for every conclusion.

**Status: local single-user application; full project acceptance remains open.** Core features
have synthetic tests, and small local real-LLM diagnostics exist. The
[public-document product test](docs/REAL_DOCS_EVAL.md) processed 101 PDFs locally. Its initial
baseline had 16 failed jobs; the recorded reprocess4 comparison had zero failures, with
28 completed and 14 partial estimate jobs. These are dated processing and coverage results,
not real-document accuracy or a new measurement of the current code. Independent human labels,
final research runs, production acceptance and browser acceptance of the latest annotation
changes remain open. Public documents and their contents stay in ignored local storage;
committed test datasets are synthetic.

## Architecture

```mermaid
flowchart LR
  WEB["browser"] -->|same-origin /api/v1| BFF["web (Next.js 16): server-side BFF"]
  BFF -->|server-only bearer token| API["api (FastAPI)"]
  API --> PG[("PostgreSQL 17")]
  API --> FS[("storage: local FS")]
  API -->|enqueue| RD[("Redis: Celery broker, heartbeats")]
  RD --> WK["workers (Celery solo pools):<br/>control / pipeline / index / research queues"]
  WK --> DP["document_processing: PyMuPDF + Tesseract OCR"]
  DP --> EX["extraction: RU/KZ rules, LLM fallback for missed fields"]
  WK --> PG
  WK --> FS
  API --> AG["agents: LangChain tools"]
  AG --> RT["retrieval: E5 embeddings + Qdrant (dense + BM25)"]
  AG --> INF["inference: MockLlm / OpenAI-compatible (Ollama, hosted) + BudgetGuard"]
  EX --> INF
  RES["research: datasets, freeze, runner"] --> INF
  RES --> EV["evaluation: scoring, bootstrap, Holm"]
  CLI["qurylys-research CLI"] --> RES
  WK --> RES
  RT --> QD[("Qdrant, profile rag")]
  INF --> LED[("llm_call_ledger in PG")]
```

Modular monolith (ADR-001). Job state lives in PostgreSQL; Redis only carries task messages. Details:
[`docs/SYSTEM_ARCHITECTURE.md`](docs/SYSTEM_ARCHITECTURE.md).

## Features and status

Status is taken from the git history and the code, not from plans.

| Capability | Status | Notes |
|---|---|---|
| Projects, PDF upload (type/size/corrupt/duplicate checks, idempotency), immutable originals | Done | 25 MiB default limit |
| Async processing: 8-status job state machine, retries, zombie fencing, cancel, persisted per-stage status | Done (code) | RU/KK stage status/duration; max 3 attempts. Production defines separate control, pipeline, index and research consumers. The all-queue development worker can delay control tasks; local runtime isolation still needs acceptance evidence |
| Project-document indexing (`project_docs` collection in Qdrant, `document.index_status`, re-index sweeper) | Done | E5 embeddings on the `index` queue; assistant `search_documents` reads it |
| PyMuPDF text + rotation-aware bbox, RU/KZ rule extraction of 7 contract fields | Done | synthetic fixtures only |
| BoQ table extraction in the job pipeline, Decimal validation, contract vs BoQ findings | Done | synthetic fixtures only |
| Document Analyzer UI: PDF with evidence overlay, review (approve / correct / reject), append-only history | Done | real API and mock mode |
| Review workflow: LangGraph human-in-the-loop, displayed-sequence checks on corrections | Done | |
| Validation findings UI and review-session UI | Done | |
| OCR for scanned pages (Tesseract kaz+rus+eng, deskew) | Done | measured on synthetic scans only |
| LLM extraction fallback for fields rules/OCR left `not_found` | Done; smoke-tested only | rules always win; local Qwen3-4B diagnostic: 80 correct filled fields + 1 correct null out of 84 units, 3 wrong unlocated values ([quality verification](docs/QUALITY_VERIFICATION_2026-11-05.md)); synthetic, not thesis results |
| LLM layer: provider interface, mock, Ollama / hosted via OpenAI-compatible adapter, budget guard, call ledger | Done | hosted calls need an explicit per-project and global opt-in |
| Norms RAG: clause-aware chunking, multilingual-e5-small, Qdrant with project boundary, hybrid dense + BM25 (RRF) | Done | 5 public documents, 4632 chunks; small eval sets |
| Document Assistant (LangChain tool loop, 7 read-only tools, citations, tool trace) | Done; weak with the small local model | strict tool-set match 11/13 in a small synthetic diagnostic; numeric grounding blocked one response. Exact tool selection is distinct from correct source-backed answers ([quality verification](docs/QUALITY_VERIFICATION_2026-11-05.md)) |
| Persistent project chat history | Implemented | immutable public answers, citations and traces; bounded history reads do not call models; [API contract](docs/API_CONTRACTS.md) |
| Server-side BFF | Implemented | browser uses same-origin API routes; `QURYLYS_API_TOKEN` stays on the server; uploads and PDF range responses pass through the proxy |
| Project archive/restore and settings | Implemented | archive changes visibility while preserving originals/history; project settings do not establish per-project authorization |
| Project audit events | Implemented | append-only event ledger and bounded read API; shared-token access, no authenticated human identity |
| Package completeness | Implemented | versioned user-defined checklists, stored inspections and append-only decisions; without a checklist, classification only; no legal completeness verdict |
| Product annotation and evaluation (Lab) | Implemented; latest browser acceptance pending | blind/assisted forms, BoQ page samples, drafts/submission, adjudication, stored scores and local export; separate from research gold. Synthetic test labels do not establish real-document accuracy; [guidelines](docs/ANNOTATION_GUIDELINES.md) |
| Research Path A: dataset import/validation, config freeze, randomized idempotent runner, scoring, paired bootstrap, Holm, CSV export, CLI + API | Done (code) | no frozen final run yet; no real gold labels yet |
| Research pilot run (synthetic fixture, mock model) | Done (code) | pilot results are labelled non-confirmatory |
| Research Lab UI (persisted runs, call inspector, stored analysis, CSV/JSON downloads) | Done | downloads pin an analysis snapshot and verify recorded CSV hashes; no recomputation |
| Database migrations 0001 to 0019 | Present in source | include chat history, audit events, package checks, product annotation and extraction flags; deployment must verify the applied head. CI configuration includes migration checks; a remote CI pass is not claimed |
| Observability: JSON logs with request/job ids, `/metrics` (Prometheus), worker/beat heartbeats in `/health/ready` | Done | no bundled Prometheus/Grafana yet; see [`docs/OPERATIONS.md`](docs/OPERATIONS.md) |
| Architecture import check (`make arch-check`, CI) | Done | 8 documented exceptions and 1 allowed cycle listed in `backend/scripts/check_imports.py` |
| Security hardening (auth token, hosted-call policy, resource limits, quotas) | Done | open items listed in [`docs/SECURITY_HARDENING.md`](docs/SECURITY_HARDENING.md) |
| Performance work (reusable inspection workers, layout-free table detection) | Done | see Measured results |
| CI | Written | `.github/workflows/ci.yml` (lint, types, arch check, unit + integration tests, migrations, web, image builds); GitHub run status not recorded here |
| VLM extraction (Qwen3-VL) | Partial internal protocol / awaiting owner | bounded local adapter, immutable attempts and guarded historical candidate receipts implemented; product job publication and approved model execution pending; no VLM quality results ([protocol](docs/LOCAL_VISION_PROTOCOL.md)) |
| PaddleOCR comparison | Planned / awaiting owner | heavy dependency, needs owner approval |
| Real-dataset experiment (real documents, two independent annotators) | Planned / awaiting owner | |
| Research Path A final run (540 calls per model) and Path B experiment | Planned | needs real LLM runs and real gold labels |
| Per-project access control and user roles | Planned | one shared token currently grants access to all projects |
| Seal/signature presence candidates | Experimental, default off | `unknown|candidates`, never authenticity; detector quality has not been benchmarked |

“Implemented” describes source capability, not production or thesis acceptance. The expanded
engineering queue and its human/model/deployment gates remain in
[ALL_TASKS_PLAN.md](.orchestrator/ALL_TASKS_PLAN.md); the latest work and verification limits are in
[CURRENT_CHECKPOINT.md](.orchestrator/CURRENT_CHECKPOINT.md).

## Measured results

Numbers below are backed by recorded experimental runs. All of them come from small or synthetic data,
on one 8 GB laptop, and are regression guards, not production accuracy claims. Local real-LLM
smoke tests are documented separately in `docs/REAL_MODEL_EVAL.md`; no final research result exists.

**OCR** (Tesseract 5.5.4, synthetic scans, 3 repetitions, Apple M2; [`docs/OCR_BENCHMARK.md`](docs/OCR_BENCHMARK.md)):

- Character error rate 0.00% to 1.05% on four synthetic scan fixtures. The renders are clean vector
  text, so this is an upper bound.
- Deskew: CER on a degraded Kazakh-letter page fell from 15.9% to 0.3% (n = 1 page).
- Field accuracy on OCR text: 27/28 fields (the miss is a Cyrillic/Latin look-alike in a contract number).
- Kazakh-specific letters: 342/346 recognised (98.8%); small n per letter.
- Not measured: real scans, handwriting, stamps, tables.

**Retrieval** (multilingual-e5-small + Qdrant; [`backend/src/qurylys/retrieval/README.md`](backend/src/qurylys/retrieval/README.md)):
self-built sets, one annotator. Dev n = 18 (13 RU, 5 KK); held-out n = 10 (5 RU, 5 KK), written before
any hybrid run. One query moves MRR@5 by 5.6 points on dev and 10 points on held-out. Differences are
not statistically significant.

| Set | Mode | Hit@5 | MRR@5 |
|---|---|---|---|
| Dev (n = 18) | dense | 0.778 | 0.678 |
| Dev (n = 18) | hybrid (default) | 0.833 | 0.713 |
| Held-out (n = 10) | dense | 0.900 | 0.850 |
| Held-out (n = 10) | hybrid (default) | 1.000 | 0.925 |

- Kazakh retrieval is weaker than Russian in every mode (dev KK Hit@5 0.600 dense, RU 0.846).
- Indexing 4632 chunks: 37.8 s on MPS (122 chunks/s), peak RSS about 850 MB.

**Performance** ([`docs/PERFORMANCE.md`](docs/PERFORMANCE.md)): medians on an 8 GB MacBook Air M2 that was
memory-saturated and swapping, with other apps running. Single-page synthetic PDFs; n = 5 unless noted.

| Measurement | Before | After |
|---|---|---|
| Upload request, `contract_ru` (n = 20) | 282 ms | 7.9 ms |
| Job end to end, isolation on, `contract_ru` | 879 ms | 613 ms |
| Job end to end, isolation on, `boq_ru_grid` | 1276 ms | 608 ms |
| In-process BoQ pipeline, `boq_ru_grid` (RSS) | 144 ms (496 MB) | 22.5 ms (128 MB) |

- Hybrid search: 5.8 ms median vs 1.65 ms dense (Qdrant only). Query embedding on MPS adds 8 to 17 ms.
- Isolated pipeline still costs about 0.5 s per document (a fresh child process per job); this was not changed.
- Research runner with a zero-latency mock: about 159 calls/s, database-bound. This says nothing about real models.

## Quick start

Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node 24+, and for OCR `tesseract` with
Russian and Kazakh data. Full guide: [`docs/DEV_SETUP.md`](docs/DEV_SETUP.md).

```sh
make up              # Postgres + Redis
cd backend && uv sync && cd ..
make migrate
make api             # terminal 1: http://localhost:8001/docs
make worker          # terminal 2: Celery worker + beat for all queues (solo pool)
                     # or two terminals: make worker-control / make worker-heavy
make web             # terminal 3: http://localhost:3000
```

Other targets: `make up-rag` (adds Qdrant), `make test`, `make test-integration`, `make lint`,
`make typecheck`, `make arch-check`, `make synthetic`, `make index-norms`, `make research-help`. `make help` lists all.
For a UI demo without a backend, set `NEXT_PUBLIC_USE_MOCKS=true` in `web/.env.local`.
For the scripted real-stack synthetic workflow (including optional offline mock research),
see [`docs/SYNTHETIC_DEMO.md`](docs/SYNTHETIC_DEMO.md).

## Research pipeline

The research question: how do the language of a document (RU, KZ, mixed) and its terminology
(standard vs variant glossary forms) affect field-extraction accuracy of LLMs?

- **Path A** (verified text, LLM, scoring) is the protocol under test: 6 conditions
  (RU/KZ/MIXED x STANDARD/VARIANT), 15 contracts + 15 BoQ excerpts, 3 repetitions, 540 planned
  calls per model. Scoring is normalized exact match; confidence intervals come from a paired
  document-level bootstrap (2000 resamples) with Holm correction over the primary contrasts.
- **Pre-registration:** the configuration (prompt, schema, glossary, normalization and scoring
  hashes, dataset manifest, seeds) is frozen and hashed before a run; frozen configs and gold labels
  are immutable in the database, and changes require a derived config. Every model attempt is
  recorded in a ledger with a hard hosted-cost cap. See [`docs/RESEARCH_DESIGN.md`](docs/RESEARCH_DESIGN.md),
  [`docs/ANALYSIS_PLAN.md`](docs/ANALYSIS_PLAN.md), [`docs/DECISIONS.md`](docs/DECISIONS.md).
  Submitted protocol vs code: [`docs/PROTOCOL_ALIGNMENT.md`](docs/PROTOCOL_ALIGNMENT.md);
  launch checklist: [`docs/RUN_READINESS.md`](docs/RUN_READINESS.md).
  Research ethics: [`reviewer information sheet`](docs/research/REVIEWER_INFORMATION_SHEET.md),
  [`consent form`](docs/research/REVIEWER_CONSENT_FORM.md),
  [`data management plan`](docs/research/DATA_MANAGEMENT_PLAN.md),
  [`rights request template`](docs/research/RIGHTS_REQUEST_TEMPLATE.md).
- **Path B** (PDF, OCR/VLM, extraction) is a separate protocol and is never mixed with Path A
  results (ADR-003). It is future work.
- **Status:** the pipeline is built and tested on synthetic data with a mock model. The final
  540-call run has not been executed, and no real gold labels exist.
- **CLI:** `qurylys-research import-dataset | validate | freeze | run | status | score | analyze | export`.
  `run --dry-run` prints the call plan and a cost estimate without calling any model; hosted runs
  need `--i-confirm-hosted`. Try `make research-help`.

## Security note

This is a **local, single-user MVP**. Do not expose it to a network or the public internet.

- Authentication is optional: set `QURYLYS_API_TOKEN` to require a bearer token on `/api/*`. One token
  grants access to every project; there is no per-project access control or multi-user model.
- Docker ports bind to 127.0.0.1. Hosted LLM calls are off by default and need an explicit per-project
  opt-in. Secrets belong in environment variables only.
- Prompt-injection handling in the assistant (untrusted-data wrapping, read-only tools, server-bound
  project id) is implemented but has not had an independent security review.
- Open items, such as rate limiting and research-API quotas, are listed in
  [`docs/SECURITY_HARDENING.md`](docs/SECURITY_HARDENING.md).

## Limitations

- Accuracy measurements use synthetic documents. The public-document product test measures
  observed processing and coverage without independent gold; real-document accuracy remains unknown.
- **Real-LLM results are smoke tests only:** one local 4B model on a few synthetic documents
  ([`docs/REAL_MODEL_EVAL.md`](docs/REAL_MODEL_EVAL.md)); the research pilot has not been run on a real
  model for results. No accuracy claim about LLMs is made.
- Independent human gold labels remain pending. The product annotation workflow is separate
  from immutable research gold; artificial acceptance-test labels cannot fill that evidence gap.
- Retrieval evaluation has 18 + 10 queries labelled by a single person; hybrid gains are not significant.
- Norms corpus licensing needs an owner decision before any public release.
- Confidence values from OCR or models are uncalibrated and are never shown as probabilities.
- Single shared API token only; no multi-user roles, no per-project access control and no
  per-client rate limiting. The append-only audit ledger records application events, but a
  shared token does not establish the identity of a human actor.

## Technology decisions

| Decision | Choice | Record |
|---|---|---|
| Application structure | Modular monolith | [ADR-001](docs/adr/001-modular-monolith.md) |
| Extraction order | Deterministic rules and Decimal first, models only for unresolved fields | [ADR-002](docs/adr/002-deterministic-first-extraction.md) |
| Product vs research | Separate pipelines, Path A and B never mixed | [ADR-003](docs/adr/003-separate-product-and-research-pipelines.md) |
| LLM runtime | Local Ollama, opt-in hosted, hard budget | [ADR-004](docs/adr/004-ollama-local-with-optional-hosted-providers.md) |
| Task queue | Celery on Redis, state in PostgreSQL | [ADR-005](docs/adr/005-redis-as-celery-broker.md) |
| Vector store | Qdrant (Postgres stays the source of truth); hybrid dense + BM25 | [ADR-006](docs/adr/006-qdrant-vs-pgvector.md) |
| Agents | LangChain for tools, LangGraph only for the review workflow | [ADR-007](docs/adr/007-langchain-tools-langgraph-review.md) |

More: [`docs/PRD.md`](docs/PRD.md), [`docs/BUSINESS_PROCESSES.md`](docs/BUSINESS_PROCESSES.md),
[`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md), [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md).

## Credits

Built with Claude Code + Codex as AI pair programmers.

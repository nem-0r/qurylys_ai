# Qurylys AI

Bilingual (Russian / Kazakh) construction-document intelligence and research platform.
It extracts fields from construction contracts and bills of quantities (BoQ), shows every value
next to its source location in the PDF, lets a reviewer approve or correct values in an append-only
history, and includes a pre-registered research pipeline that measures how document language and
terminology affect LLM extraction accuracy.

> **What this is not.** Qurylys is an AI-assisted workbench, not a certified expert review. It does
> not decide legality, authenticity of seals or signatures, or permitting outcomes. A human stays
> responsible for every conclusion.

**Status: local single-user MVP under active development.** Only synthetic data is committed.
No real or private documents are in this repository.

## Architecture

```mermaid
flowchart LR
  WEB["web (Next.js 16)"] -->|REST /api/v1| API["api (FastAPI)"]
  API --> PG[("PostgreSQL 17")]
  API --> FS[("storage: local FS")]
  API -->|enqueue| RD[("Redis: Celery broker")]
  RD --> WK["worker (Celery, solo pool)"]
  WK --> DP["document_processing: PyMuPDF + Tesseract OCR"]
  DP --> EX["extraction: RU/KZ rules"]
  WK --> PG
  WK --> FS
  API --> AG["agents: LangChain tools"]
  AG --> RT["retrieval: E5 embeddings + Qdrant"]
  AG --> INF["inference: MockLlm / OpenAI-compatible (Ollama, hosted) + BudgetGuard"]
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
| Async processing with 8-status job state machine, retries, zombie fencing, cancel | Done | job-level retry, max 3 attempts; the stuck-job sweeper exists but is not scheduled by default |
| PyMuPDF text + rotation-aware bbox, RU/KZ rule extraction of 7 contract fields | Done | synthetic fixtures only |
| Document Analyzer UI: PDF with evidence overlay, review (approve / correct / reject), append-only history | Done | real API and mock mode |
| OCR for scanned pages (Tesseract kaz+rus+eng, deskew) | Done | measured on synthetic scans only |
| LLM layer: provider interface, mock, Ollama / hosted via OpenAI-compatible adapter, budget guard, call ledger | Done | hosted calls are opt-in; not yet used by the document pipeline |
| Research Path A: dataset import/validation, config freeze, randomized idempotent runner, scoring, paired bootstrap, Holm, CSV export, CLI + partial API | Done (code) | no frozen final run yet; no real gold labels yet |
| Research Lab UI | In progress | |
| Norms RAG: clause-aware chunking, multilingual-e5-small, Qdrant with project boundary | Done | 5 public documents, 4632 chunks |
| Document Assistant (LangChain tool loop, 7 read-only tools, citations, tool trace) | Done (scripted-model tests) | not yet evaluated on a real LLM |
| BoQ table extraction (grid / borderless / split-row fixtures) | In progress | helpers and synthetic fixtures; not in the job pipeline yet |
| Decimal BoQ validation, contract vs BoQ comparison, findings | Planned | `validation` package is empty |
| LangGraph human-in-the-loop review | Planned | dependency installed, no graph code |
| VLM extraction, Path B experiment, package completeness, seal presence, auth | Planned / later | |
| CI | Written | `.github/workflows/ci.yml`, not yet run on GitHub |

### Screenshots

TODO: add screenshots of the Document Analyzer (evidence highlight and review history) and the
Research Lab once they are captured from a running instance. None are included yet.

## Measured numbers

Only numbers committed in the repository are quoted. All of them come from small or synthetic data
and are regression guards, not production accuracy claims.

**OCR (Tesseract 5.5.4, synthetic scans, 3 repetitions, Apple M2)** from
[`docs/OCR_BENCHMARK.md`](docs/OCR_BENCHMARK.md):

- Character error rate 0.00% to 1.05% on four synthetic scan fixtures (RU, KZ, mixed, degraded KZ). The
  renders are clean vector text rasterised by the same toolchain, so this is an upper bound.
- Deskew mattered: CER on a degraded Kazakh page dropped from 15.9% to 0.3% (n = 1 page).
- Field accuracy on OCR text: 27/28 (the miss is a Cyrillic/Latin look-alike in a contract number).
- Kazakh-specific letters: 342/346 correctly recognised (98.8%), small n per letter.
- No real scans, handwriting, stamps or tables were measured.

**Retrieval (multilingual-e5-small + Qdrant)** from
[`backend/src/qurylys/retrieval/README.md`](backend/src/qurylys/retrieval/README.md): n = 18 queries
(13 RU, 5 KK), relevance labelled by one person, no tuning. NOT a benchmark; each query moves a
metric by 5.6 points.

| Subset | n | Hit@1 | Hit@5 | MRR@5 |
|---|---|---|---|---|
| All | 18 | 0.611 | 0.778 | 0.678 |
| RU | 13 | 0.692 | 0.846 | 0.746 |
| KK | 5 | 0.400 | 0.600 | 0.500 |

Kazakh retrieval is clearly weaker; hybrid BM25 is the next candidate. Indexing 4632 chunks took
37.8 s on MPS (122 chunks/s) on an 8 GB MacBook Air M2.

**Research results:** none yet. The final 540-call run has not been executed, and the pipeline is
exercised only on synthetic data.

## Quick start

Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node 24+, and for OCR `tesseract` with
Russian and Kazakh data. Full guide: [`docs/DEV_SETUP.md`](docs/DEV_SETUP.md).

```sh
make up              # Postgres + Redis
cd backend && uv sync && cd ..
make migrate
make api             # terminal 1: http://localhost:8001/docs
make worker          # terminal 2: Celery worker (solo pool)
make web             # terminal 3: http://localhost:3000
```

Other targets: `make up-rag` (adds Qdrant), `make test`, `make test-integration`, `make lint`,
`make typecheck`, `make synthetic`, `make index-norms`, `make research-help`. `make help` lists all.
For a UI demo without a backend, set `NEXT_PUBLIC_USE_MOCKS=true` in `web/.env.local`.

## Research pipeline

The research question: how do the language of a document (RU, KZ, mixed) and its terminology
(standard vs variant glossary forms) affect field-extraction accuracy of LLMs?

- **Path A** (verified text, LLM, scoring) is the protocol under test: 6 conditions
  (RU/KZ/MIXED x STANDARD/VARIANT), 15 contracts + 15 BoQ excerpts, 3 repetitions, 540 planned
  calls per model. Scoring is normalized exact match; confidence intervals come from a paired
  document-level bootstrap (2000 resamples) with Holm correction over the primary contrasts.
- **Path B** (PDF, OCR/VLM, extraction) is a separate protocol and is never mixed with Path A
  results (ADR-003). It is future work.
- **Pre-registration:** the configuration (prompt, schema, glossary, normalization and scoring
  hashes, dataset manifest, seeds) is frozen and hashed before the final run; frozen configs are
  immutable and changes require a derived config. Raw model outputs are stored immutably, and
  every model attempt is recorded in a ledger with a hard hosted-cost cap.
  See [`docs/RESEARCH_DESIGN.md`](docs/RESEARCH_DESIGN.md), [`docs/ANALYSIS_PLAN.md`](docs/ANALYSIS_PLAN.md),
  [`docs/DECISIONS.md`](docs/DECISIONS.md).
- **CLI:** `qurylys-research import-dataset | validate | freeze | run | status | score | analyze | export`.
  `run --dry-run` prints the call plan and a cost estimate without calling any model; hosted runs
  need `--i-confirm-hosted`. Try `make research-help`.

## Security note

This is a **local, single-user MVP with no authentication**. Do not expose it to a network or the
public internet. Docker ports bind to 127.0.0.1, hosted LLM calls are off by default and need an
explicit per-project opt-in, and secrets belong in environment variables only. Prompt-injection
handling in the assistant (untrusted-data wrapping, read-only tools, server-bound project id) is
implemented but has not had an independent security review.

## Limitations

- All measurements use synthetic documents; real-world scans and layouts will be worse.
- Gold labels by two independent annotators do not exist yet, so no accuracy claim about LLMs is made.
- Norms corpus licensing needs an owner decision before any public release.
- Retrieval evaluation has 18 queries labelled by a single person.
- Confidence values from OCR or models are uncalibrated and are never shown as probabilities.
- No auth, no multi-user roles, no audit-event table yet.

## Technology decisions

| Decision | Choice | Record |
|---|---|---|
| Application structure | Modular monolith | [ADR-001](docs/adr/001-modular-monolith.md) |
| Extraction order | Deterministic rules and Decimal first, models only for unresolved fields | [ADR-002](docs/adr/002-deterministic-first-extraction.md) |
| Product vs research | Separate pipelines, Path A and B never mixed | [ADR-003](docs/adr/003-separate-product-and-research-pipelines.md) |
| LLM runtime | Local Ollama, opt-in hosted, hard budget | [ADR-004](docs/adr/004-ollama-local-with-optional-hosted-providers.md) |
| Task queue | Celery on Redis, state in PostgreSQL | [ADR-005](docs/adr/005-redis-as-celery-broker.md) |
| Vector store | Qdrant (Postgres stays the source of truth) | [ADR-006](docs/adr/006-qdrant-vs-pgvector.md) |
| Agents | LangChain for tools, LangGraph only for the review workflow | [ADR-007](docs/adr/007-langchain-tools-langgraph-review.md) |

More: [`docs/PRD.md`](docs/PRD.md), [`docs/BUSINESS_PROCESSES.md`](docs/BUSINESS_PROCESSES.md),
[`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md), [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md).

## Credits

Built with Claude Code + Codex as AI pair programmers.

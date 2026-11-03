# Orchestrator board
Statuses: todo | doing | review | done | blocked. Owner: codex | sonnet:<agent> | haiku:<agent> | opus:main.
Every task is done only when its acceptance check was RUN and passed (record evidence).

## W1 — vertical slice (target 2026-11-10)
| ID | Task | Owner | Status | Acceptance |
|---|---|---|---|---|
| W1-01 | Frontend shell + design system + mock layer | codex | doing | lint/typecheck/build/vitest pass; visual check |
| W1-02 | Commit docs (BP, PRD, arch, data model, API, ADR-006/007) | opus:main | todo | committed |
| W1-03 | Cross-doc consistency review (BP ↔ DATA_MODEL ↔ API ↔ brief) | sonnet:code-reviewer | todo | findings list; fixes applied |
| W1-04 | DB models W1 (project, document, document_page, processing_job, job_attempt, extraction_run, extracted_field, field_evidence, field_review) + Alembic initial migration | sonnet:backend-engineer | todo | `alembic upgrade head` on docker pg; unit tests |
| W1-05 | Storage abstraction (local FS, sha256, immutable originals, safe paths) | sonnet:backend-engineer | todo | tests incl. path traversal, duplicate |
| W1-06 | Projects + documents API (upload multipart, size/type validation, dedupe → 409/200, 202 + job) | sonnet:backend-engineer | todo | API tests; problem+json errors |
| W1-07 | Celery app + process_document task + job state machine + idempotency | sonnet:backend-engineer | todo | duplicate-delivery test; illegal transition test |
| W1-08 | PyMuPDF inspection + text blocks + bbox (rotation-normalized, top-left points) | sonnet:ai-inference-engineer | todo | tests: rotated page, empty PDF, corrupt PDF, scanned detection |
| W1-09 | Rule-based contract field extraction (RU/KZ regex: number, date, amount, parties, deadline) + evidence | opus:main design / sonnet impl | todo | golden synthetic fixtures RU+KZ |
| W1-10 | Synthetic contract PDFs generator (RU, KZ, mixed, rotated) | haiku:docs-writer→sonnet | todo | fixtures in datasets/synthetic |
| W1-11 | Fields/pages/file endpoints + review (append-only) | sonnet:backend-engineer | todo | API tests |
| W1-12 | Wire frontend Document Analyzer to real API, highlight evidence | codex | todo | E2E: upload → see highlight |
| W1-13 | Independent review of W1 | codex review + sonnet:code-reviewer | todo | blocking findings fixed |
| W1-14 | Owner explanation + exercise (Russian) | opus:main | todo | delivered |

## W2 — LLM layer + Research Path A (target 2026-11-17)
LlmProvider (mock/ollama/hosted) + BudgetGuard; structured extraction schemas; research tables; dataset import + provenance; glossary; condition variants; gold annotation workflow (2 reviewers); experiment config freeze; randomized runner with repetition idempotency; normalization; scoring; bootstrap CI; exports; pilot run (5 excerpts) — HUMAN GATE before freeze.

## W3 — OCR/BoQ/VLM/RAG (target 2026-11-24)
Scan detection, OCR engine benchmark (Tesseract vs PaddleOCR), OpenCV preprocessing, BoQ tables, Decimal validation, contract↔BoQ comparison (dated VAT), Qwen3-VL regions (HUMAN GATE download), embeddings + Qdrant + norms corpus, retrieval eval.

## W4 — Agent + LangGraph + hardening (target 2026-12-03)
LangChain tools + tool-calling eval; LangGraph review with interrupt/checkpoint; CI; security review; README/demo; final 540-call run (HUMAN GATE).

## Log
- 2026-11-03: M0 done (commit 2785b26). Docs written by agents. Codex W1-01 running.

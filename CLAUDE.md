# Qurylys AI — project rules for Claude Code

Bilingual (RU/KZ) construction document intelligence & research platform.
Owner is learning AI engineering: **all communication in Russian**; code, identifiers, commits, docs in English.

## Non-negotiables
- Deterministic-first: regex/parsing/Decimal/geometry before any model. Never use an LLM for arithmetic.
- Research Path A (verified text -> LLM -> scoring) and Path B (PDF -> OCR/VLM -> extraction) are separate protocols. Never mix results.
- Never fabricate metrics, test results, confidence values or human review.
- Raw model outputs and original uploads are immutable; corrections are append-only.
- No real/private documents, secrets or model weights in git. Hosted LLM calls are opt-in, budget ~$20 total.
- Do not download large models or add heavy deps without asking.
- After each meaningful feature: explain in Russian (problem, tech, alternatives, decision, data flow, failure modes, tests, interview questions, exercise).

## Layout
- `backend/` — FastAPI modular monolith, package `qurylys` (src layout, uv).
- `web/` — Next.js UI (later).
- `infra/docker-compose.yml` — postgres+redis (default), qdrant (`--profile rag`).
- `datasets/` — only synthetic data committed; pilot/research = manifests only.
- `docs/` — architecture, ADRs in `docs/adr/`.

## Commands (run from backend/)
- `uv run pytest` — unit tests (integration/ollama markers excluded by default)
- `uv run pytest -m integration` — needs `docker compose -f ../infra/docker-compose.yml up -d`
- `uv run ruff check . && uv run ruff format .` / `uv run mypy src`
- `uv run uvicorn qurylys.api.main:app --reload`

## Subagent model routing (cost control)
- opus: architecture, research methodology, final review (`architect`, `research-engineer`)
- sonnet: implementation from a clear spec, tests, frontend (`backend-engineer`, `ai-inference-engineer`, `code-reviewer`)
- haiku: search, docs, mechanical edits (`docs-writer`)
Delegate only well-scoped tasks with explicit file paths and acceptance criteria. Main session integrates and verifies.

## Codex tasks
Always launch Codex via `.orchestrator/codex_run.sh <task.md> <log> [sandbox]` (background). It auto-resumes the same Codex session after usage limits reset (retry every 15 min, up to 12 h). Exit 75 = gave up on limits.

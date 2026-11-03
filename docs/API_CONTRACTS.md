# API Contracts — v1

Status: Draft v1 (2026-11-03). Paths match `docs/requirements/PRODUCT_BRIEF.md` (frontend codes against them). FastAPI generates OpenAPI at `/openapi.json`; this doc is the human contract.

## Conventions

- Base path `/api/v1`, JSON, `snake_case`, UUIDv7 ids as strings, timestamps RFC 3339 UTC, money/quantities as **decimal strings** (`"1250000.00"`) to avoid JS float loss.
- Errors: RFC 9457 `application/problem+json`:
  ```json
  {"type": "https://qurylys.local/errors/duplicate-document", "title": "Duplicate document",
   "status": 409, "detail": "File already uploaded to this project", "instance": "/api/v1/projects/…/documents",
   "request_id": "…", "errors": [{"loc": ["body","file"], "msg": "…"}], "existing_id": "…"}
  ```
- Pagination: cursor-based. `?limit=50&cursor=<opaque>` → `{"items": [...], "next_cursor": "…" | null}`. Default limit 50, max 200. Cursor = base64 of `(created_at, id)`.
- Async pattern: long operations return **202 Accepted** with a job resource and `Location: /api/v1/jobs/{job_id}`; clients poll (SSE later).
- Idempotency: `Idempotency-Key` header (UUID) accepted on upload, process/reprocess, experiment run. Same key + same body → same response; same key + different body → 422.
- Auth: none in local MVP (bound to 127.0.0.1). All resource queries are project-scoped to allow adding authz without path changes.
- Request id: `X-Request-ID` accepted/echoed.

| Status | Use |
|---|---|
| 200/201 | read / created |
| 202 | job accepted |
| 400 | malformed request |
| 404 | not found |
| 409 | duplicate document, illegal state transition, frozen config |
| 413 | upload too large |
| 415 | unsupported file type |
| 422 | validation error, idempotency key mismatch |
| 429 | hosted LLM budget exhausted (`type: …/budget-exceeded`) |
| 503 | dependency unavailable (model runtime, DB) |

## Shared schemas

```jsonc
// Job
{"id": "uuid", "document_id": "uuid", "kind": "process|reprocess|index",
 "status": "PENDING|QUEUED|PROCESSING|COMPLETED|PARTIALLY_COMPLETED|FAILED|CANCELLED|RETRYING",
 "attempts": 1, "error": {"category": "corrupt_pdf", "message": "…"} | null,
 "stage_timings": {"inspect": 12, "text": 140}, "created_at": "…", "finished_at": "…" | null}

// Evidence
{"page_no": 1, "bbox": [72.0, 140.5, 310.2, 156.0], "page_width": 595.3, "page_height": 841.9,
 "text_span": "Договор № 12/24", "source": "text_layer|ocr|vlm"}

// ExtractedField
{"id": "uuid", "field_name": "total_amount", "value_type": "decimal",
 "raw_value": "1 250 000,00 тенге", "normalized_value": "1250000.00",
 "current_value": "1250000.00", "method": "rule|ocr|llm|vlm", "rule_id": "contract.amount.v1",
 "uncalibrated_confidence": null, "evidence_status": "located|unlocated|not_applicable",
 "evidence": [Evidence], "validation_status": "ok|warning|error|unchecked",
 "reviews": [{"id": "uuid", "action": "approve|correct|reject", "corrected_value": null,
              "reason_code": "ocr_error", "comment": "", "reviewer": "local", "created_at": "…"}]}
```

## Projects

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/projects` | `{"name": "ЖК Нурлы", "description": null, "allow_hosted_llm": false}` | 201 Project |
| GET | `/projects` | — | 200 page of Project |
| GET | `/projects/{id}` | — | 200 Project `{id, name, description, allow_hosted_llm, document_count, created_at}` |

## Documents

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/documents` | multipart `file`, optional `doc_type`. → **202** `{"document_id", "job_id", "job": Job}`. 409 duplicate (problem has `existing_id`), 413, 415 |
| GET | `/projects/{id}/documents` | page of Document |
| GET | `/documents/{id}` | Document `{id, project_id, filename_original, sha256, size_bytes, doc_type, language, page_count, status, created_at}` |
| GET | `/documents/{id}/file` | original PDF bytes, `application/pdf`, `Content-Disposition: inline`, ETag = sha256 |
| GET | `/documents/{id}/pages` | `[{page_no, width, height, rotation, has_text_layer, is_probably_scanned}]` |
| GET | `/documents/{id}/fields` | `{"extraction_run_id", "fields": [ExtractedField]}` from job's `current_run_id`; `?run_id=` for older runs |
| GET | `/documents/{id}/jobs` | list of Job |
| POST | `/documents/{id}/process` | → 202 Job; 409 if a job is active |
| POST | `/documents/{id}/reprocess` | `{"methods": ["rule","llm"], "provider": "ollama"}` → 202 Job (new extraction_run) |
| GET | `/jobs/{id}` | Job |
| POST | `/jobs/{id}/cancel` | 200 Job; 409 if terminal |

## Review

| Method | Path | Body |
|---|---|---|
| POST | `/documents/{id}/fields/{field_id}/reviews` | `{"action": "approve"}` or `{"action": "correct", "value": "1250000.00", "reason_code": "wrong_value", "comment": "…"}` → 201 Review. Never mutates the prediction. 422 if `correct` without value |

## Validation

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/validate` | → 202 Job (runs rule set incl. package completeness, BoQ arithmetic, contract↔BoQ) |
| GET | `/projects/{id}/findings` | `?category=&severity=&review_status=` → page of Finding `{id, category, severity, rule_id, provenance, explanation, expected, actual, affected_field_ids, evidence: [Evidence], review_status}` |
| PATCH | `/findings/{id}` | `{"review_status": "accepted|dismissed", "comment": "…"}` |

## Assistant

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/chat` | `{"conversation_id": null, "message": "…", "provider": "ollama|hosted"}` → 200 `{"conversation_id", "answer", "citations": [{"kind": "field|chunk|norm", "id", "evidence": Evidence}], "tool_trace": [{"tool", "args", "status", "result_summary", "latency_ms"}], "model": {"provider","model_id"}}`. SSE variant `Accept: text/event-stream` later |
| GET | `/conversations/{id}` | messages + tool trace |
| POST | `/reviews/{thread_id}/resume` | LangGraph human decision `{"finding_id", "decision": "approve|reject|correct", "value": null}` (W4) |

## Research

| Method | Path | Notes |
|---|---|---|
| GET | `/research/datasets` | `[{id, name, version, kind, frozen_at, completeness: {samples, variants, approved_gold, missing}}]` |
| POST | `/research/experiments` | `{"name", "path": "A", "dataset_id", "provider", "model_id", "params", "prompt_version", "repetitions": 3, "is_pilot": true}` → 201 Experiment (status `planned`) |
| POST | `/research/experiments/{id}/freeze` | computes hashes; 409 if dataset incomplete/unfrozen |
| GET | `/research/experiments/{id}` | `{config, run: {status, planned_calls, completed_calls, failed_calls, cost_usd, randomization_seed}}` |
| POST | `/research/experiments/{id}/run` | Idempotency-Key required → 202 Job; 409 if not frozen; 429 if budget would be exceeded (pre-estimated) |
| GET | `/research/experiments/{id}/calls` | page of model_call (raw output inspector) `?condition=&parse_status=` |
| GET | `/research/experiments/{id}/results` | `{"status", "by_field": [...], "by_condition": [{"condition", "accuracy", "ci95": [lo, hi], "n"}], "paired_diffs": [{"language", "standard_minus_variant_pp", "ci95"}], "error_categories": {...}, "macro_avg"}`; 409 while not completed unless `?partial=true` (then flagged `"incomplete": true`) |
| GET | `/research/experiments/{id}/export?format=csv|json` | per-call rows + manifest (config hashes, software versions, seed) |

# API Contracts — v1

Status: v1, synced with the implemented code (2026-11-04). Where this document and the code disagree, the code wins and this document is corrected. Each section is marked **Implemented** or **Planned** (not mounted yet). FastAPI generates OpenAPI at `/openapi.json`; this doc is the human contract. The API listens on port 8001 in local development (see `docs/DEV_SETUP.md`).

## Conventions

- Base path `/api/v1`, JSON, `snake_case`, UUIDv7 ids as strings, timestamps RFC 3339 UTC, money/quantities as **decimal strings** (`"1250000.00"`) to avoid JS float loss.
- Errors: RFC 9457 `application/problem+json`:
  ```json
  {"type": "https://qurylys.local/errors/duplicate-document", "title": "Duplicate document",
   "status": 409, "detail": "File already uploaded to this project", "instance": "/api/v1/projects/…/documents",
   "request_id": "…", "errors": [{"loc": ["body","file"], "msg": "…", "type": "…"}],
   "code": "E_DUPLICATE", "existing_document_id": "…", "existing_id": "…"}
  ```
- Pagination: cursor-based. `?limit=50&cursor=<opaque>` → `{"items": [...], "next_cursor": "…" | null}`. Default limit 50, max 200, newest first. Cursor = urlsafe base64 of `created_at|id`; a malformed cursor is 400 `invalid-cursor`. Exception: `/research/runs/{id}/calls` pages by execution order (`order_position` ascending).
- Async pattern: long operations return **202 Accepted** with a job resource and `Location: /api/v1/jobs/{job_id}`; clients poll (SSE later).
- Idempotency: `Idempotency-Key` header (UUID) accepted (max 128 chars) on upload and process/reprocess. Same key + same body → the stored response is replayed; same key + different body → 422 `idempotency-key-mismatch`. Keys are scoped per project (upload) or per `kind:document` (process/reprocess). Research endpoints do not use it.
- Auth: none in local MVP (CORS allows `QURYLYS_CORS_ORIGINS`, default `http://localhost:3000`; do not expose publicly). All resource queries are project-scoped to allow adding authz without path changes.
- Request id: `X-Request-ID` accepted/echoed.

| Status | Use |
|---|---|
| 200/201 | read / created (re-approving an already approved value returns 200 with the existing review) |
| 202 | job or run accepted |
| 304 | `GET /documents/{id}/file` with matching `If-None-Match` |
| 400 | malformed cursor |
| 404 | not found |
| 409 | duplicate document, active job, terminal job, review conflict, frozen config, illegal run transition, refused run/freeze |
| 413 | upload too large |
| 415 | not a PDF, or encrypted PDF |
| 422 | validation error, corrupt PDF, idempotency key mismatch, no-change correction, dataset validation |
| 429 | hosted LLM budget exhausted (`budget-exceeded`, chat) |
| 503 | storage, database or chat model unavailable / not configured |

### Error-code table

`type` is `https://qurylys.local/errors/<slug>`. `code` is an extra stable machine code on some upload/job errors.

| Status | slug | `code` | Raised when |
|---|---|---|---|
| 413 | `payload-too-large` | `E_TOO_LARGE` | body exceeds `QURYLYS_MAX_UPLOAD_BYTES` (default 25 MiB). Checked by ASGI middleware from `Content-Length` (plus 64 KiB multipart overhead), by counting bytes for chunked bodies, and exactly while streaming to disk |
| 415 | `unsupported-media-type` | `E_UNSUPPORTED_FORMAT` | file does not start with `%PDF-` |
| 415 | `encrypted-pdf` | `E_ENCRYPTED` | password-protected PDF |
| 422 | `corrupt-pdf` | `E_CORRUPT_PDF` | PDF cannot be parsed or has no pages |
| 422 | `validation-error` | - | request validation (`errors[]` with `loc`/`msg`/`type`), bad `doc_type` (allowed: `contract`, `boq`, `other`), correction without value/reason, value not valid for the field type |
| 409 | `duplicate-document` | `E_DUPLICATE` | same SHA-256 already in the project; `existing_document_id` (alias `existing_id`) |
| 409 | `job-active` | `E_JOB_ACTIVE` | process/reprocess while the document has a PENDING/QUEUED/PROCESSING/RETRYING job; `active_job_id` |
| 409 | `job-terminal` | `E_TERMINAL` | cancel of a finished job |
| 409 | `review-conflict` | - | `expected_seq` is stale; `latest_seq` |
| 422 | `no-change` | - | correction equals the current value |
| 422 | `idempotency-key-mismatch` | - | key reused with a different request |
| 404 | `file-missing` | `E_INTEGRITY` | row exists but the stored original does not |
| 503 | `storage-unavailable` | `E_STORAGE` | storage write failed; nothing persisted |
| 503 | `dependency-unavailable` | - | database unreachable |
| 400 | `invalid-cursor` | - | malformed pagination cursor |
| 404 | `not-found`, `http-404` | - | unknown resource / route |
| 409 | `freeze-refused`, `config-frozen`, `run-refused`, `invalid-run-transition` | - | research state rules |
| 422 | `dataset-import-invalid`, `dataset-validation-failed` | - | research dataset checks; `details[]` |
| 429 | `budget-exceeded` | - | chat: hosted budget cap; includes `tool_trace`, `model` |
| 503 | `model-not-configured`, `model-unavailable` | - | chat: no `QURYLYS_CHAT_*` model / provider failure |

## Shared schemas

```jsonc
// Job  (document jobs; `scope` is always "document" today)
{"id": "uuid", "scope": "document", "document_id": "uuid", "kind": "process|reprocess",
 "status": "PENDING|QUEUED|PROCESSING|COMPLETED|PARTIALLY_COMPLETED|FAILED|CANCELLED|RETRYING",
 "cancel_requested": false, "attempts": 1,
 "error": {"category": "corrupt_pdf", "message": "…"} | null,
 "stage_timings": {"inspect": 12, "text": 140} | null, "created_at": "…", "finished_at": "…" | null}
// stage_timings keys are job_stage names (inspect, text, ocr, extract today; see BP-03).

// Evidence
{"page_no": 1, "bbox": [72.0, 140.5, 310.2, 156.0], "page_width": 595.3, "page_height": 841.9,
 "text_span": "Договор № 12/24" | null, "source": "text_layer|ocr|vlm"}
// bbox: PDF points, origin top-left of the displayed page, rotation already applied.

// ExtractedField
{"id": "uuid", "field_name": "total_amount", "value_type": "decimal",
 "raw_value": "1 250 000,00 тенге", "normalized_value": "1250000.00",
 "current_value": "1250000.00",          // latest review result, else the prediction
 "candidate_value": null,                // new prediction that differs from a reviewed value (after reprocess)
 "review_seq": 0,                        // send back as expected_seq when reviewing
 "method": "rule|ocr|llm|vlm", "rule_id": "contract.amount.v1",
 "uncalibrated_confidence": null, "evidence_status": "located|unlocated|not_applicable",
 "evidence": [Evidence], "validation_status": "ok|warning|error|unchecked",
 "reviews": [Review]}

// Review (append-only)
{"id": "uuid", "field_id": "uuid", "seq": 1, "action": "approve|correct|reject",
 "corrected_value": null, "resulting_value": "1250000.00", "reason_code": "ocr_error" | null,
 "comment": null, "reviewer": "local", "created_at": "…"}
```

Decimal fields are always strings; money is presented with scale 2.

## Projects (Implemented)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/projects` | `{"name": "ЖК Нурлы", "description": null, "allow_hosted_llm": false}` (name 1-120 chars) | 201 Project |
| GET | `/projects` | - | 200 page of Project |
| GET | `/projects/{id}` | - | 200 Project `{id, name, description, allow_hosted_llm, document_count, created_at}` |

## Documents and jobs (Implemented)

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/documents` | multipart `file`, optional `doc_type` (`contract\|boq\|other`, default stored as `unknown`), optional `Idempotency-Key`. → **202** `{"document_id", "job_id", "job": Job}` with `Location: /api/v1/jobs/{job_id}`. The job is already `QUEUED` in the response. Errors: 409 duplicate, 413, 415, 422, 503 (see error table) |
| GET | `/projects/{id}/documents` | page of Document |
| GET | `/documents/{id}` | Document `{id, project_id, filename_original, sha256, size_bytes, doc_type, language, page_count, status (UPLOADED\|PROCESSED\|PROCESSING_FAILED), created_at}` |
| GET | `/documents/{id}/file` | original PDF, `application/pdf`, `Content-Disposition: inline`, `ETag` = sha256, 304 on `If-None-Match` |
| GET | `/documents/{id}/pages` | `[{page_no, width, height, rotation, has_text_layer, is_probably_scanned}]` |
| GET | `/documents/{id}/fields` | `{"extraction_run_id": uuid\|null, "fields": [ExtractedField]}` from the newest job's `current_run_id`; `?run_id=` for an older run of this document (404 otherwise). Reviews belong to `(document, field_name)` so they survive reprocessing |
| GET | `/documents/{id}/jobs` | list of Job |
| POST | `/documents/{id}/process` | → 202 Job (`kind: process`); 409 `job-active` if a job is active |
| POST | `/documents/{id}/reprocess` | `{"methods": ["rule"], "provider": null}` → 202 Job (`kind: reprocess`, new extraction run). Only the deterministic `rule` method exists; `llm`/`vlm` are rejected with 422 until implemented |
| GET | `/jobs/{id}` | Job |
| POST | `/jobs/{id}/cancel` | 200 Job. PENDING/QUEUED/RETRYING become `CANCELLED` immediately. PROCESSING sets `cancel_requested=true`; the worker stops at the next stage boundary and keeps its results. Terminal job: 409 `job-terminal` |

Reprocess always creates a new job and extraction run; earlier runs, fields and reviews are never modified. Retry policy of a job: see BP-03 (transient errors only, up to `QURYLYS_JOB_MAX_ATTEMPTS`=3 attempts in total, 30 s delay).

## Review (Implemented)

| Method | Path | Body |
|---|---|---|
| POST | `/documents/{id}/fields/{field_id}/reviews` | `{"action": "approve\|correct\|reject", "expected_seq": 0, "value": "1250000.00", "reason_code": "ocr_error\|wrong_value\|wrong_field\|formatting\|other", "comment": "…", "reviewer": "local"}` → 201 Review |

- `expected_seq` is required: the `review_seq` the client last saw for this field name. A mismatch is 409 `review-conflict` with `latest_seq`, and nothing is written.
- `correct` requires `value` and `reason_code`; the value is validated and canonicalised by field type (decimal, date, currency); a value equal to the current one is 422 `no-change`.
- `approve` of an already approved identical value returns 200 with the existing review (no new row). `reject` sets the resulting value to null.
- The prediction is never mutated; each review stores `corrected_value` and `resulting_value`.

## Validation and findings (Planned, not mounted)

The `validation` package is empty in the current code. Intended contract:

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/validate` | → 202 Job (BoQ arithmetic, contract↔BoQ comparison). Package completeness is **not** part of v1 (BP-11, later) |
| GET | `/projects/{id}/findings` | `?category=&severity=&review_status=` → page of Finding `{id, category, severity, rule_id, provenance, explanation, expected, actual, affected_field_ids, evidence, review_status}` |
| PATCH | `/findings/{id}` | `{"review_status": "accepted\|dismissed", "comment": "…"}`. `review_status` enum: `open` (default), `accepted`, `dismissed` |

## Assistant (Implemented, not yet committed)

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/chat` | `{"message": "…" (1-4000 chars), "conversation_id": null\|"[A-Za-z0-9._-]{1,64}"}` → 200 `{"conversation_id", "answer", "citations": [{"ref": "S1", "kind": "document\|norm", "document_id", "page_no", "bbox", "clause_id", "title"}], "tool_trace": [{"tool", "args", "status": "ok\|empty\|error\|unavailable\|rejected", "duration_ms", "result_summary"}], "model": "provider/model", "usage": {"model_calls", "input_tokens", "output_tokens", "cost_usd"}, "warnings": []}`. Synchronous; no SSE. 503 `model-not-configured` unless `QURYLYS_CHAT_PROVIDER` and `QURYLYS_CHAT_MODEL_ID` are set; 429 `budget-exceeded`; 503 `model-unavailable` |
| GET | `/conversations/{id}` | **Planned**: no conversation endpoint exists; the only server-side record is the optional JSONL tool trace (`QURYLYS_CHAT_TRACE_PATH`) and the `llm_call_ledger` |
| POST | `/reviews/{thread_id}/resume` | **Planned** (LangGraph human-in-the-loop, BP-08); no graph code exists yet |

Tools available to the model (read-only): `search_documents`, `search_norms`, `get_document_metadata`, `get_extracted_fields`, `retrieve_source_evidence`, `calculate_boq_line` (Decimal), `list_findings`. The project id is bound server-side, never taken from the model. Limits: 6 model iterations, 12 tool calls, 60 s total per turn.

## Research (Implemented: experiments and runs; the rest is CLI-only or planned)

Router prefix `/api/v1/research`. Dataset import, validation, scoring, analysis and export run through the `qurylys-research` CLI, not HTTP.

| Method | Path | Notes |
|---|---|---|
| POST | `/research/experiments` | create a draft **config** (`name`, `prompt_version`, `provider`, `model_id`, `path` A\|B, `is_hosted`, `hosted_opt_in`, `params`, `prompt_template_text`, `output_schema`, `glossary_id`, `derived_from_id`, `budget_cap_usd`, `repetitions` 1-10, `bootstrap_resamples`) → 201 Experiment. Seeds are derived from pre-registered strings, never supplied |
| GET | `/research/experiments`, `/research/experiments/{id}` | page / one Experiment (incl. `freeze_sha256`, `freeze_manifest`, `frozen_at`) |
| POST | `/research/experiments/{id}/freeze` | body: `normalization_sha256`, `scoring_sha256`, optional `normalization_version`, `dataset_id`, `software_versions`, `frozen_by`. 409 `freeze-refused` if inputs are incomplete. A frozen config is immutable (changes require a derived config) |
| POST | `/research/experiments/{id}/runs` | `{"kind": "pilot\|final", "dataset_id": null}` → 201 Run, `Location: /api/v1/research/runs/{id}`. 409 `run-refused` for a final run unless the config is frozen and intact, the dataset is frozen, a completed pilot exists in the config's derivation chain, and no other non-cancelled final run exists (pilot runs may use an unfrozen config); hosted configs also need `hosted_opt_in` and a dataset with `hosted_use_permitted` |
| GET | `/research/runs/{id}` | progress (calls by status, outcomes, cost) |
| POST | `/research/runs/{id}/start` | → 202 and enqueues a Celery task. Allowed from `planned`, `incomplete`, `paused` |
| POST | `/research/runs/{id}/pause` · `/resume` · `/cancel` | `pause`: in_progress → paused; `resume`: → 202 and re-enqueue; `cancel` keeps all rows. Illegal moves: 409 `invalid-run-transition` |
| GET | `/research/runs/{id}/calls` | page of calls in execution order, `?status=pending\|started\|terminal&include_raw=false`; `include_raw=true` returns the immutable raw model output |

Run statuses: `planned`, `in_progress`, `paused`, `completed`, `incomplete`, `failed`, `cancelled`. Call statuses: `pending`, `started`, `terminal`; call outcomes: `ok`, `invalid_json`, `schema_error`, `infra_failure`.

**Planned, not mounted** (use the CLI): `GET /research/datasets`, `GET .../results`, `GET .../export`. The analysis output (CLI `analyze`/`export`) contains condition accuracy with bootstrap CIs and contrasts. Contrast sign convention is fixed in code: C1 = pooled **VARIANT minus STANDARD**, C2 = KZ_S minus RU_S, C3 = MIX_S minus RU_S, all in percentage points. A future results endpoint must expose the same `contrast_id` rows, not a `standard_minus_variant` field.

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
- Auth: optional single-tenant bearer token. `QURYLYS_API_TOKEN` unset = open API (local dev only); set = `Authorization: Bearer <token>` required on every `/api/*` request (401 `unauthorized`), constant-time compare. `/health*`, `/metrics` and the OpenAPI pages are outside `/api` and not token-gated (production: Caddy does not route `/metrics`). One token = access to every project; there is no per-project authorization. CORS allows `QURYLYS_CORS_ORIGINS` (default `http://localhost:3000`). All resource queries are project-scoped so authz can be added without path changes.
- Request id: `X-Request-ID` is accepted when it matches `[A-Za-z0-9._-]{1,128}` (otherwise a UUID is generated), echoed in the response header and in problem+json bodies (`request_id`), and propagated to the worker logs of any job the request enqueues.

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
| 429 | hosted LLM budget exhausted (`budget-exceeded`, chat); also request-concurrency limits on uploads/chat (`QURYLYS_MAX_CONCURRENT_*`) |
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
| 409 | `finding-conflict`, `finding-superseded`, `illegal-transition` | - | finding `expected_version` is stale / the finding belongs to an older validation run / the status change is not allowed |
| 409 | `review-in-progress`, `not-pending`, `not-stalled` | - | review session busy, decision targets a finding that is not pending, session cannot be recovered |
| 503 | `review-start-failed` | - | review graph failed before its first checkpoint; retry |
| 422 | `llm-not-allowed` | - | reprocess with `llm` against a hosted provider without `QURYLYS_HOSTED_LLM_ENABLED` and `project.allow_hosted_llm` |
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
 "stage_timings": {"inspect": 12, "text": 140} | null,
 "latest_attempt_no": 1 | null,
 "stages": [{"stage": "text", "status": "succeeded|failed|skipped",
             "duration_ms": 140 | null, "error_code": "stage_failed" | null}],
 "created_at": "…", "finished_at": "…" | null}
// stages are persisted facts from latest_attempt_no, not inferred from timings.
// Empty stages means no recorded details yet; it does not mean every stage succeeded.
// Native/provider error text is not exposed. Timings and stage rows use the same attempt.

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
| GET | `/projects` | `?archived=active\|archived\|all&limit=&cursor=` (default `active`; filter precedes keyset pagination) | 200 page of Project |
| GET | `/projects/{id}` | - | 200 Project `{id, name, description, allow_hosted_llm, document_count, archived_at, created_at}` |
| PATCH | `/projects/{id}` | Partial `name`, `description` (nullable), `allow_hosted_llm` (strict boolean); omitted values stay unchanged. Unknown fields rejected. | 200 Project |
| POST | `/projects/{id}/archive` | No body; idempotent | 200 Project with `archived_at` |
| POST | `/projects/{id}/restore` | No body; idempotent | 200 Project with `archived_at: null` |

Archive only organizes visibility: the project, documents, history, uploads and other existing operations remain accessible by ID. It neither deletes data nor introduces read-only authorization. Archive/restore and changed settings are audited atomically; settings audit payloads contain changed field names only. Hosted model permission defaults to false and changes only when explicitly submitted. The UI confirms archive/restore and moves the active selection to another active project when the selected project is archived. A default-language setting is not implemented.


## Documents and jobs (Implemented)

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/documents` | multipart `file`, optional `doc_type` (`contract\|boq\|other`, default stored as `unknown`), optional `Idempotency-Key`. → **202** `{"document_id", "job_id", "job": Job}` with `Location: /api/v1/jobs/{job_id}`. The job is already `QUEUED` in the response. Errors: 409 duplicate, 413, 415, 422, 503 (see error table) |
| GET | `/projects/{id}/documents` | page of Document |
| GET | `/documents/{id}` | Document `{id, project_id, filename_original, sha256, size_bytes, doc_type, language, page_count, status (UPLOADED\|PROCESSED\|PROCESSING_FAILED), index_status (not_indexed\|pending\|indexed\|failed), latest_job {id, kind, status, finished_at}\|null, created_at}` |
| GET | `/documents/{id}/file` | original PDF, `application/pdf`, `Content-Disposition: inline`, `ETag` = sha256, 304 on `If-None-Match` |
| GET | `/documents/{id}/pages` | `[{page_no, width, height, rotation, has_text_layer, is_probably_scanned}]` |
| GET | `/documents/{id}/fields` | `{"extraction_run_id": uuid\|null, "fields": [ExtractedField]}` from the newest job's `current_run_id`; `?run_id=` for an older run of this document (404 otherwise). Reviews belong to `(document, field_name)` so they survive reprocessing |
| GET | `/documents/{id}/jobs` | list of Job |
| POST | `/documents/{id}/process` | → 202 Job (`kind: process`); 409 `job-active` if a job is active |
| POST | `/documents/{id}/reprocess` | `{"methods": ["rule"] \| ["rule","llm"], "provider": null}` → 202 Job (`kind: reprocess`, new extraction run). `rule` is required and always runs first; `llm` adds the fallback for fields the rules left `not_found` (local Ollama by default; a hosted provider additionally needs `QURYLYS_HOSTED_LLM_ENABLED` and `project.allow_hosted_llm`, else 422 `llm-not-allowed`). `vlm` does not exist (422) |
| GET | `/documents/{id}/boq-lines` | `{"extraction_run_id", "lines": [BoqLine]}` for the current run (or `?run_id=`, `?row_kind=`): `row_index`, `row_kind`, `page_no`, `item_code`, `description`, `unit_raw/unit_normalized`, `quantity`, `unit_price`, `line_total` (decimal strings) with their `*_raw` texts, `section`, `method`, `table_mode`, `parse_flags`, `row_bbox`, `cells` (per column text + bbox), `page_width/page_height` |
| GET | `/jobs/{id}` | Job |
| POST | `/jobs/{id}/cancel` | 200 Job. PENDING/QUEUED/RETRYING become `CANCELLED` immediately. PROCESSING sets `cancel_requested=true`; the worker stops at the next stage boundary and keeps its results. Terminal job: 409 `job-terminal` |

Reprocess always creates a new job and extraction run; earlier runs, fields and reviews are never modified. Retry policy of a job: see BP-03 (transient errors only, up to `QURYLYS_JOB_MAX_ATTEMPTS`=3 attempts in total, 30 s delay). Jobs lost by the broker or abandoned by a dead worker are republished / reclaimed by the beat-scheduled sweeper, so a job can stay `QUEUED` or `PROCESSING` for up to about one lease (35 min) plus the sweep interval in the worst case. After a document is processed it is indexed asynchronously; `Document.index_status` reports it.

## Review (Implemented)

| Method | Path | Body |
|---|---|---|
| POST | `/documents/{id}/fields/{field_id}/reviews` | `{"action": "approve\|correct\|reject", "expected_seq": 0, "value": "1250000.00", "reason_code": "ocr_error\|wrong_value\|wrong_field\|formatting\|other", "comment": "…", "reviewer": "local"}` → 201 Review |

- `expected_seq` is required: the `review_seq` the client last saw for this field name. A mismatch is 409 `review-conflict` with `latest_seq`, and nothing is written.
- `correct` requires `value` and `reason_code`; the value is validated and canonicalised by field type (decimal, date, currency); a value equal to the current one is 422 `no-change`.
- `approve` of an already approved identical value returns 200 with the existing review (no new row). `reject` sets the resulting value to null.
- The prediction is never mutated; each review stores `corrected_value` and `resulting_value`.

## Validation and findings (Implemented)

Deterministic Decimal rules (BoQ arithmetic, VAT, contract fields, contract-vs-BoQ comparison); no model decides a number. Package completeness is **not** part of v1 (BP-11, later).

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/validate` | **Synchronous**, → 201 ValidationRun `{id, project_id, status (running\|completed\|failed), rules_version, counts, error, created_at, finished_at}`; `Location: /api/v1/projects/{id}/findings?run_id=…`. A project-level advisory lock serializes runs; a finding whose operands did not change keeps its previous status (a dismissed finding stays dismissed), a finding that is no longer produced becomes `resolved_by_correction`. Nothing is deleted |
| GET | `/projects/{id}/findings` | `?category=&severity=&status=&document_id=&run_id=&limit=&cursor=` (default: latest run) → `{"items": [Finding], "next_cursor", "counts": {total, by_category, by_severity, by_status}, "run": ValidationRun\|null}` |
| GET | `/findings/{id}` | Finding with `events[]` (append-only `finding_event` rows) |
| PATCH | `/findings/{id}` | `{"status": "open\|confirmed\|dismissed", "expected_version": 1, "comment": "…", "reviewer": "local"}`; stale version → 409 `finding-conflict`, finding of an older run → 409 `finding-superseded`, disallowed move → 409 `illegal-transition` |

Finding: `{id, validation_run_id, project_id, document_id, category (missing\|arithmetic_mismatch\|unsupported_value\|document_inconsistency\|requires_review\|rule_error), severity (info\|warning\|error), rule_id, subject_key, provenance (rule\|model), explanation, expected, actual, details, affected_fields, affected_lines, affected_field_ids, affected_boq_line_ids, evidence[], status (open\|confirmed\|dismissed\|resolved_by_correction), version, previous_finding_id, created_at, updated_at}`; `expected`/`actual` are strings.

## Review sessions (Implemented, LangGraph, BP-08)

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/reviews` | → 201 ReviewSession; runs validation, then pauses on the first open finding. `Location: /api/v1/reviews/{session_id}` |
| GET | `/reviews/{session_id}` | `{"session_id", "project_id", "status": "awaiting_review\|completed\|stalled", "resumable", "pending": {finding, …}\|null, "progress", "history[]", "report"\|null}` |
| POST | `/reviews/{session_id}/resume` | `{"decision": "confirm\|dismiss\|correct", "finding_id", "expected_version", "comment", "corrected_value", "field_id", "expected_field_seq", "reviewer"}`; `correct` needs `corrected_value` and `expected_field_seq` and appends a field review. 409 `not-pending` / `review-in-progress`; a decision the services refuse is recorded as `rejected` and returned as that problem |
| POST | `/reviews/{session_id}/recover` | continue a `stalled` session from its checkpoint; 409 `not-stalled` otherwise |

## Assistant (Implemented)

| Method | Path | Notes |
|---|---|---|
| POST | `/projects/{id}/chat` | `{"message": "…" (1-4000 chars), "conversation_id": null\|"[A-Za-z0-9._-]{1,64}"}` → 200 `{"conversation_id", "answer", "citations": [{"ref": "S1", "kind": "document\|norm", "document_id", "page_no", "bbox", "clause_id", "title"}], "tool_trace": [{"tool", "args", "status": "ok\|empty\|error\|unavailable\|rejected", "duration_ms", "result_summary"}], "model": "provider/model", "usage": {"model_calls", "input_tokens", "output_tokens", "cost_usd"}, "warnings": []}`. Synchronous; no SSE. 503 `model-not-configured` unless `QURYLYS_CHAT_PROVIDER` and `QURYLYS_CHAT_MODEL_ID` are set; 429 `budget-exceeded`; 503 `model-unavailable` |
| GET | `/conversations/{id}` | **Planned**: no conversation endpoint exists; the only server-side record is the optional JSONL tool trace (`QURYLYS_CHAT_TRACE_PATH`) and the `llm_call_ledger` |

Tools available to the model (read-only): `search_documents`, `search_norms`, `get_document_metadata`, `get_extracted_fields`, `retrieve_source_evidence`, `calculate_boq_line` (Decimal), `list_findings`. The project id is bound server-side, never taken from the model. Limits: 6 model iterations, 12 tool calls, 60 s total per turn.

## Research (Implemented: experiments, runs and persisted result downloads)

Router prefix `/api/v1/research`. Dataset import, validation, scoring and analysis generation
run through the `qurylys-research` CLI. HTTP/UI can download already persisted analysis results;
downloads do not start analysis, model calls or freeze operations.

| Method | Path | Notes |
|---|---|---|
| POST | `/research/experiments` | create a draft **config** (`name`, `prompt_version`, `provider`, `model_id`, `path` A\|B, `is_hosted`, `hosted_opt_in`, `params`, `prompt_template_text`, `output_schema`, `glossary_id`, `derived_from_id`, `budget_cap_usd`, `repetitions` 1-10, `bootstrap_resamples`) → 201 Experiment. Seeds are derived from pre-registered strings, never supplied |
| GET | `/research/experiments`, `/research/experiments/{id}` | page / one Experiment (incl. `freeze_sha256`, `freeze_manifest`, `frozen_at`) |
| POST | `/research/experiments/{id}/freeze` | body: `normalization_sha256`, `scoring_sha256`, optional `normalization_version`, `dataset_id`, `software_versions`, `frozen_by`. 409 `freeze-refused` if inputs are incomplete. A frozen config is immutable (changes require a derived config) |
| POST | `/research/experiments/{id}/runs` | `{"kind": "pilot\|final", "dataset_id": null}` → 201 Run, `Location: /api/v1/research/runs/{id}`. 409 `run-refused` for a final run unless the config is frozen and intact, the dataset is frozen, a completed pilot exists in the config's derivation chain, and no other non-cancelled final run exists (pilot runs may use an unfrozen config); hosted configs also need `hosted_opt_in` and a dataset with `hosted_use_permitted` |
| GET | `/research/runs/{id}` | progress (calls by status, outcomes, cost) |
| POST | `/research/runs/{id}/start` | → 202 and enqueues a Celery task. Allowed from `planned`, `incomplete`, `paused` |
| POST | `/research/runs/{id}/pause` · `/resume` · `/cancel` | `pause`: in_progress → paused; `resume`: → 202 and re-enqueue; `cancel` keeps all rows. Illegal moves: 409 `invalid-run-transition` |
| GET | `/research/runs/{id}/analysis` | latest persisted analysis of the run exactly as exported (`analysis_run_ids`, `analysis_plan_sha256`, condition accuracy with CIs, contrasts); never recomputed by the API |
| GET | `/research/runs/{id}/exports/{filename}` | authenticated download of a registered CSV, `analysis.json` (verified persisted result rows) or `manifest.json` (sanitized DB receipt). Optional `?analysis_id=<uuid>` pins both analysis and download to the displayed snapshot and must belong to the run. Unknown filename:404; missing/corrupt/oversized artifact:409. CSV bytes are SHA-256 verified and unchanged; JSON includes no server filesystem paths. The legacy unhashed disk manifest is not served. Downloads are bounded to64MiB per CSV and100000parsed rows. |
| GET | `/research/runs/{id}/calls` | page of calls in execution order, `?status=pending\|started\|terminal&include_raw=false`; `include_raw=true` returns the immutable raw model output |

Run statuses: `planned`, `in_progress`, `paused`, `completed`, `incomplete`, `failed`, `cancelled`. Call statuses: `pending`, `started`, `terminal`; call outcomes: `ok`, `invalid_json`, `schema_error`, `infra_failure`.

**Planned, not mounted** (use the CLI): `GET /research/datasets`. The analysis output (CLI `analyze`/`export`) contains condition accuracy with bootstrap CIs and contrasts. Contrast sign convention is fixed in code: the primary contrasts are S1 = RU_V minus RU_S, S2 = KZ_V minus KZ_S, S3 = MIX_V minus MIX_S (D12/D32); secondary: C1 = pooled **VARIANT minus STANDARD**, C2 = KZ_S minus RU_S, C3 = MIX_S minus RU_S; all in percentage points. `family` is `primary`, `secondary`, `exploratory` or `sensitivity` (BoQ 5-field macro, `analysis_variant` `ALL_BOQ5` / `EXCL_INFRA_BOQ5`). `GET /research/runs/{id}/analysis` exposes the same `contrast_id` rows (there is no `standard_minus_variant` field).

## Product annotation calendar validation (Implemented)

Annotation date labels must name a real calendar date, including leap-year rules.
ISO-shaped text such as `2025-02-31` is rejected with 422 `invalid-label` /
`invalid-date`; `DATE:1900-02-29` in a deadline returns `invalid-deadline`.
This applies to drafts, final submissions and adjudications before any labels
are appended. Supported RU/KK printed dates and valid ISO dates remain accepted.
This is a write-time annotation check; frozen research normalisers and existing
stored labels/results are unchanged.

## Product annotation adjudication (Implemented)

`POST /api/v1/eval/tasks/{id}/adjudications` appends a decision. Besides
`annotator`, `unit`, `flag`, `raw_value`, and mandatory `rationale`, the body
requires `expected_basis: {a_id, b_id, adjudication_id}`. Each key is required
and accepts a label UUID or null. Use the submitted A/B IDs displayed by the
disputes response and null for `adjudication_id`; a correction of an existing
decision must supply its current ID too. Missing basis returns 422.

Assignment, label publication and adjudication share a task/document row lock
through commit. After acquiring it, adjudication reloads submitted heads and
rejects a changed basis with 409 `adjudication-basis-changed` before appending
anything. The UI retains the draft and rationale, refreshes disputes, and
requires explicit review before a retry. A failed refresh keeps writes blocked.
Direct database writers must follow the same locking protocol. This does not
make annotation labels research gold or establish extraction accuracy.

## System endpoints (Implemented)

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness only: `{"status": "ok", "version"}`; touches no dependency |
| GET | `/health/ready` | readiness: `{"status": "ok\|degraded", "database", "redis", ["embedder"], "workers", "beat"}`. 503 when the database or Redis is unavailable or the embedder is loading/failed. `workers` (`ok`, `missing`, `missing_queues:<names>`) and `beat` (`ok`, `missing`) come from Redis heartbeats: absent means `degraded` with HTTP 200, or HTTP 503 when `QURYLYS_HEALTH_REQUIRE_WORKERS=1` (production). Worker/beat keys are only reported once database and Redis are up |
| GET | `/health/retrieval` | embedder state (`unloaded\|loading\|ready\|failed`), pinned model revision, `index_version`, `warmup_enabled` |
| GET | `/metrics` | Prometheus text exposition for the internal network (not in OpenAPI, not routed by Caddy); 404 when `QURYLYS_METRICS_ENABLED=0`. Families: see `docs/OPERATIONS.md` section 3 |


### Annotation draft after submission

`POST /api/v1/eval/tasks/{task_id}/documents/{document_id}/labels` checks prior
submission for this annotator/role under the task/document transaction lock.
After submission, changed draft content (`submit=false`, including new BoQ rows,
flags, evidence or comments) returns 409 `assignment-already-submitted` and appends
nothing. Empty/identical retries return 201 `{saved:[],submitted:true}`. Explicit
`submit=true` corrections remain append-only and must satisfy submission
completeness. The UI locks a stale editor and refreshes its submitted snapshot;
a failed refresh retains the rejected local draft with an explicit unsaved notice.
No original labels, stored score runs or exports are rewritten.

### Large editable annotation assignments

The labels endpoint accepts at most 2000 labels per request. The web editor saves
larger editable assignments sequentially in portions of at most 2000; preceding
portions use `submit=false`, and only the last carries the requested submission
flag. The server checks completeness against merged saved heads. This sequence
is not atomic: a refused or interrupted later request leaves earlier drafts
persisted. The UI retains the full unsaved draft, reports partial saving, and
protects acknowledged rows from removal or silent omission. An explicit retry
replays the portions; identical drafts append nothing. Concurrent submission
stops further portions and refreshes the submitted form. The raw endpoint remains
available for atomic bounded writes and explicit post-submission corrections;
the editable-assignment batching helper does not implement those corrections.

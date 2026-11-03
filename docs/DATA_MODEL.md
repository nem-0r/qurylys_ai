# Data Model — Qurylys AI

Status: Draft v1 (2026-11-03). PostgreSQL 17, SQLAlchemy 2.x, Alembic.

## Conventions

- **Primary keys: UUIDv7** for every table, generated in the application (`uuid_utils.uuid7()`; Python 3.12 stdlib lacks uuid7, PG17 lacks `uuidv7()`). Why: IDs are needed *before* insert (job_id is the Celery task id; model_call ids pre-allocated by the randomized schedule), they are safe to expose in URLs (not enumerable), and v7 is time-ordered, so B-tree inserts stay local unlike v4.
- Timestamps: `timestamptz`, `created_at` default `now()`; mutable tables also have `updated_at`.
- Money/quantities: `NUMERIC(20,4)` (amounts) / `NUMERIC(20,6)` (quantities, unit prices). Never float. Python side: `Decimal`.
- Enums: `text` + `CHECK` constraint (cheaper to migrate than native enums).
- JSONB only for provider-specific raw payloads and genuinely variable metadata; anything we filter, join or constrain on is a column.
- Parent/child FKs cascade on parent removal unless stated; research rows are never removed by the application.
- **bbox convention**: `bbox numeric[4] = [x0, y0, x1, y1]` in PDF points, origin top-left of the page *as displayed* (page rotation already applied). `document_page.width/height` are in the same space.

## ER diagram

```mermaid
erDiagram
  project ||--o{ document : contains
  document ||--o{ document_page : has
  document ||--o{ processing_job : "processed by"
  processing_job ||--o{ job_attempt : "attempted as"
  job_attempt ||--o| extraction_run : produces
  document ||--o{ extraction_run : has
  extraction_run ||--o{ extracted_field : contains
  extraction_run ||--o{ boq_line : contains
  extracted_field ||--o{ field_evidence : "supported by"
  boq_line ||--o{ field_evidence : "supported by"
  document_page ||--o{ field_evidence : "located on"
  extracted_field ||--o{ field_review : "reviewed in"
  project ||--o{ validation_finding : has
  validation_finding }o--o{ extracted_field : affects

  research_dataset ||--o{ research_sample : contains
  research_sample ||--o{ sample_variant : "6 conditions"
  sample_variant ||--o{ gold_annotation : labeled
  research_dataset ||--o{ glossary_term : uses
  experiment_config ||--o{ experiment_run : executes
  research_dataset ||--o{ experiment_run : "evaluated in"
  experiment_run ||--o{ model_call : schedules
  sample_variant ||--o{ model_call : input
  model_call ||--o{ field_score : "scored as"
  gold_annotation ||--o{ field_score : reference
```

## Product tables

### project — W1
Workspace for one construction object. Columns: `name text not null`, `description text`, `allow_hosted_llm bool default false`, `archived_at`, timestamps. Index `created_at`. Retained until the user removes it.

### document — W1
One uploaded original file (immutable). FK `project_id`. Columns: `filename_original text` (display only), `storage_key text unique`, `sha256 char(64)`, `size_bytes bigint`, `mime_type`, `doc_type check in (contract, boq, other, unknown)`, `doc_type_method`, `language check in (ru, kk, mixed, unknown)`, `page_count int`, `status` (mirror of latest job for listing). **Unique `(project_id, sha256)`** → duplicate detection. Index `(project_id, created_at)`. Storage object cleaned by a task after the row goes away.

### document_page — W1
Geometry for correct highlighting. FK `document_id`. Columns: `page_no int` (1-based), `width/height numeric(10,2)` (points, rotation applied), `rotation smallint check in (0,90,180,270)`, `has_text_layer bool`, `text_char_count int`, `is_probably_scanned bool`. Unique `(document_id, page_no)`.

### processing_job — W1
Durable job state (not in Redis). FK `document_id`. Columns: `kind` (process, reprocess, index), `status check in (PENDING, QUEUED, PROCESSING, COMPLETED, PARTIALLY_COMPLETED, FAILED, CANCELLED, RETRYING)`, `current_run_id → extraction_run null`, `error_category`, `error_message`, `idempotency_key`, `queued_at/started_at/finished_at`. Unique `(document_id, idempotency_key)` where key not null. Partial index on `status` where in (QUEUED, PROCESSING, RETRYING) for the stuck-job sweeper.

### job_attempt — W1
One worker claim. FK `job_id`. Columns: `attempt_no`, `worker_id`, `status`, `stage_timings jsonb` (stage → ms; variable stage set, read whole), `error jsonb`, `started_at`, `finished_at`. Unique `(job_id, attempt_no)`.

### extraction_run — W1
One extraction pass with fixed method/config; reprocessing creates a new run, never overwrites. FKs `document_id`, `job_attempt_id unique null`. Columns: `pipeline_version`, `methods text[]`, `provider`, `model_id`, `model_version`, `prompt_version` (nullable for rules-only), `params jsonb`, `raw_output jsonb` (provider-specific), `status`. Index `(document_id, created_at desc)`.

### extracted_field — W1
Prediction for one scalar field; immutable after insert. FK `extraction_run_id`. Columns: `field_name` (contract_number, contract_date, customer, contractor, total_amount, currency, completion_deadline), `value_type check in (string, date, decimal, party, currency)`, `raw_value`, `normalized_value`, `normalized_decimal numeric(20,4)`, `normalized_date date`, `method check in (rule, ocr, llm, vlm)`, `rule_id`, `uncalibrated_confidence numeric(5,4)`, `evidence_status check in (located, unlocated, not_applicable)`. Unique `(extraction_run_id, field_name)`; multi-valued data goes to dedicated tables (boq_line).

### field_evidence — W1
Where a value came from. FKs `extracted_field_id null`, `boq_line_id null` (CHECK exactly one), `document_page_id`. Columns: `bbox numeric[4]`, `text_span`, `char_start`, `char_end`, `source check in (text_layer, ocr, vlm)`. Indexes on both nullable FKs.

### field_review — W1
Append-only human decisions. FK `extracted_field_id`. Columns: `action check in (approve, correct, reject)`, `corrected_value`, `reason_code`, `comment`, `reviewer` (free text until auth), `created_at`. Application never updates rows (trigger added later). Current value = latest review, else normalized prediction (view `v_field_current`).

### boq_line — W2/W3
Structured BoQ row. FK `extraction_run_id`. Columns: `row_index`, `item_code`, `description`, `unit_raw`, `unit_normalized`, `quantity numeric(20,6)`, `unit_price numeric(20,6)`, `line_total numeric(20,4)`, `section`, `method`. Unique `(extraction_run_id, row_index)`. Trigram index on `description` later.

### validation_finding — W2
Deterministic or model-produced issue. FKs `project_id`, `document_id null`, `extraction_run_id null`. Columns: `category check in (missing, arithmetic_mismatch, unsupported_value, document_inconsistency, requires_review, rule_error)`, `severity check in (info, warning, error)`, `rule_id`, `provenance check in (rule, model)`, `explanation`, `expected numeric`, `actual numeric`, `details jsonb` (rule-specific operands), `review_status check in (open, accepted, dismissed)`. Link table `validation_finding_field(finding_id, extracted_field_id)` composite PK. Index `(project_id, review_status)`.

Later: `document_chunk` (W3; id = Qdrant point id, page, bbox, text_sha256, index_version), `conversation` and `tool_execution` (W4; name, args jsonb, result jsonb, status, latency_ms), LangGraph checkpoint tables (W4; owned by `langgraph-checkpoint-postgres`, separate schema `lg`).

## Research tables — W2

### research_dataset
Columns: `name`, `version int`, `kind check in (pilot, final, synthetic)`, `frozen_at`, `content_hash char(64)`. Unique `(name, version)`. Frozen datasets reject child inserts.

### research_sample
One base excerpt (30 final + 5 pilot). FK `dataset_id`. Columns: `source_doc_ref` (manifest id), `doc_type check in (contract, boq)`, `provenance_url`, `obtained_at date`, `license_note`, `anonymization_status`. Unique `(dataset_id, source_doc_ref)`.

### sample_variant
One condition text. FK `sample_id`. Columns: `condition check in (RU_STANDARD, RU_VARIANT, KZ_STANDARD, KZ_VARIANT, MIXED_STANDARD, MIXED_VARIANT)`, `language`, `terminology check in (standard, variant)`, `text not null`, `text_sha256`, `construction_method check in (original, bilingual_original, glossary_substitution, translation)`, `substitution_log jsonb` (applied glossary term ids + offsets). Unique `(sample_id, condition)`.

### glossary_term
Frozen standard↔variant pairs. FK `dataset_id`. Columns: `concept_key`, `language`, `standard_form`, `variant_form`, `source_note`. Unique `(dataset_id, concept_key, language, variant_form)`.

### gold_annotation
Reference value per field per variant. FK `sample_variant_id`. Columns: `field_name`, `expected_value`, `canonical_value`, `support_span`, `status check in (draft, reviewer_a, reviewer_b, disputed, resolved, approved)`, `reviewer_a`, `reviewer_b`, `value_a`, `value_b`, `resolution_note`, `resolved_by`, `approved_at`. Unique `(sample_variant_id, field_name)`. Only `approved` rows are scored; the system never fills reviewer fields itself.

### experiment_config
Immutable once frozen. Columns: `name`, `path check in (A, B)`, `provider`, `model_id`, `model_version`, `params jsonb` (temperature, top_p, max_tokens, seed), `prompt_version`, `prompt_sha256`, `schema_sha256`, `normalization_sha256`, `scoring_sha256`, `glossary_sha256`, `software_versions jsonb`, `repetitions int default 3`, `frozen_at`. Unique `(name, prompt_version, model_id)`.

### experiment_run
FKs `config_id`, `dataset_id`. Columns: `status check in (planned, pilot, in_progress, completed, failed, incomplete, cancelled)`, `is_pilot`, `randomization_seed bigint`, `planned_calls`, `completed_calls`, `failed_calls`, `cost_usd numeric(10,4)`, `started_at`, `finished_at`. Index `status`.

### model_call
One planned/actual call; rows pre-created at schedule time so counts are exact. FKs `experiment_run_id`, `sample_variant_id`. Columns: `repetition_index smallint`, `order_position int`, `status check in (pending, ok, failed)`, `request_payload_sha256`, `raw_output jsonb`, `raw_text`, `parse_status check in (valid, invalid_json, schema_error, timeout, provider_error)`, `latency_ms`, `input_tokens`, `output_tokens`, `cost_usd numeric(10,6)`, `provider_request_id`, `started_at`, `finished_at`. **Unique `(experiment_run_id, sample_variant_id, repetition_index)`**; unique `(experiment_run_id, order_position)`.

### field_score
Recomputable from model_call + gold_annotation. FKs `model_call_id`, `gold_annotation_id`. Columns: `field_name`, `predicted_normalized`, `expected_normalized`, `is_correct`, `error_category check in (none, missing, incorrect, wrong_field, hallucinated, invalid_json)`, `scoring_version`. Unique `(model_call_id, field_name, scoring_version)`.

## Week plan

| Week | Tables |
|---|---|
| W1 | project, document, document_page, processing_job, job_attempt, extraction_run, extracted_field, field_evidence, field_review |
| W2 | validation_finding (+link), all research tables, boq_line if time |
| W3 | boq_line, document_chunk |
| W4 | conversation, tool_execution, LangGraph checkpoints |

## Retention

Originals and research raw outputs: kept for the life of the project/thesis. Derived renders/crops: regenerable cache. Logs: no document content. Research exports reproducible from DB + frozen config hashes.

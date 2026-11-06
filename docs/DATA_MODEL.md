# Data Model — Qurylys AI

Status: synced with Alembic revisions **0001 to 0009** and `backend/src/qurylys/db/` (2026-11-04). Where this document and the models disagree, the models win. PostgreSQL 17, SQLAlchemy 2.x, Alembic.

| Revision | Content |
|---|---|
| 0001 | W1 schema: project, document, document_page, processing_job, job_attempt, job_stage, extraction_run, extracted_field, field_evidence, field_review, idempotency_record |
| 0002 | `value_type = deadline`; at most one active job per document (partial unique index) |
| 0003 | research tables (datasets, samples, variants, glossary, gold, experiment config/run, model_call, llm_call_ledger, field_score, analysis_run) |
| 0004 | boq_line, validation_run, validation_finding, finding_event, link tables |
| 0005 | research immutability triggers, cross-process budget reservations (`llm_budget_reservation`), model_call claim token, idempotency cleanup index, sweeper indexes, `processed_page_count` |
| 0006 | `processing_job.methods` (`rule`, `llm`) and the `llm` job stage |
| 0007 | freeze lock covers re-parenting, reservation provenance |
| 0008 | `document.index_status` and index bookkeeping (project_docs indexing) |
| 0009 | indexes matching the real list / aggregate queries (built `CONCURRENTLY`) |
| 0015 | research selection coverage and supporting spans: `research_sample.source_project`/`template_id`, `research_dataset.coverage_rules`, `gold_label.supporting_span`/`span_char_start`/`span_char_end` (all nullable; no row rewritten, so frozen datasets stay untouched) |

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
  project ||--o{ validation_run : validated
  validation_run ||--o{ validation_finding : produces
  validation_finding ||--o{ finding_event : "history (append-only)"
  validation_finding }o--o{ extracted_field : affects
  validation_finding }o--o{ boq_line : affects
  processing_job ||--o{ job_stage : "stage rows"

  research_dataset ||--o{ research_sample : contains
  research_sample ||--o{ sample_variant : "6 conditions"
  research_sample ||--o{ gold_line : "BoQ gold lines"
  research_sample ||--o{ gold_label : "labeled (append-only)"
  gold_label }o--|| gold_annotation : "resolved into"
  research_sample ||--o{ gold_annotation : "resolved gold"
  glossary ||--o{ glossary_term : contains
  experiment_config ||--o{ experiment_config : "derived_from"
  experiment_config ||--o{ experiment_run : "runs (pilot|final)"
  research_dataset ||--o{ experiment_run : "evaluated in"
  experiment_run ||--o{ model_call : schedules
  sample_variant ||--o{ model_call : input
  model_call ||--o{ llm_call_ledger : "attempts"
  model_call ||--o{ field_score : "scored as"
  gold_annotation ||--o{ field_score : reference
  experiment_run ||--o{ analysis_run : analysed
```

## Product tables

### project — W1
Workspace for one construction object. Columns: `name text not null`, `description text`, `allow_hosted_llm bool default false`, `archived_at`, timestamps. Index `created_at`. Retained until the user removes it.

### document — W1
One uploaded original file (immutable). FK `project_id`. Columns: `filename_original text` (display only), `storage_key text unique`, `sha256 char(64)`, `size_bytes bigint`, `mime_type`, `doc_type check in (contract, boq, other, unknown)`, `doc_type_method`, `language check in (ru, kk, mixed, unknown)`, `page_count int`, `processed_page_count int` (0005), `status check in (UPLOADED, PROCESSED, PROCESSING_FAILED)` (mirror of the latest job for listing), and the vector-index state added by 0008: `index_status check in (not_indexed, pending, indexed, failed)` (default `not_indexed`), `index_version` (the `QURYLYS_INDEX_PROJECT_INDEX_VERSION` the points were built with), `indexed_run_id` (extraction run whose text is in Qdrant), `indexed_chunk_count`, `indexed_at`, `index_error`. **Unique `(project_id, sha256)`** → duplicate detection. Keyset list index `(project_id, created_at DESC, id DESC)` (0009). Storage object cleaned by a task after the row goes away.

### document_page — W1
Geometry for correct highlighting. FK `document_id`. Columns: `page_no int` (1-based), `width/height numeric(10,2)` (points, rotation applied), `rotation smallint check in (0,90,180,270)`, `has_text_layer bool`, `text_char_count int`, `is_probably_scanned bool`. Unique `(document_id, page_no)`.

### processing_job — W1
Durable job state (not in Redis). Columns: `scope check in (document, project, experiment_run)` (only `document` is used), FK `document_id` (required when scope is document), `kind check in (process, reprocess, index)`, `status check in (PENDING, QUEUED, PROCESSING, COMPLETED, PARTIALLY_COMPLETED, FAILED, CANCELLED, RETRYING)`, `methods text[]` (subset of `rule`, `llm`, at least one; 0006), `cancel_requested bool`, `current_run_id → extraction_run null`, `error_category`, `error_message`, `created_at/queued_at/started_at/finished_at`. Indexes: **partial unique `(document_id)` where status in (PENDING, QUEUED, PROCESSING, RETRYING)** (one active job per document, 0002); partial index on `status` for the sweeper; `(document_id, created_at DESC, id DESC)` for job lists (0009). Idempotency keys live in `idempotency_record`.

### job_attempt — W1
One worker claim. FK `job_id`. Columns: `attempt_no`, `worker_id`, `status`, `stage_timings jsonb` (stage → ms; variable stage set, read whole), `error jsonb`, `started_at`, `lease_expires_at` (the sweeper reclaims a `running` attempt whose lease expired), `finished_at`. Unique `(job_id, attempt_no)`. Results are fenced on "my attempt is still the latest running one".

### job_stage — W1
One row per executed stage of an attempt: FK `job_id`, `attempt_no`, `stage check in (inspect, detect_language, text, ocr, tables, extract, llm, validate, evidence, persist)`, `status check in (succeeded, failed, skipped)`, `started_at/finished_at/duration_ms`, `error_code`, `error_detail`. Unique per `(job_id, attempt_no, stage)`.

### idempotency_record
`key`, `scope` (project for uploads, `kind:document` for process/reprocess), `request_hash`, `response_status`, `response_body jsonb`, `created_at`. Unique `(scope, key)`; purged hourly by the `purge_idempotency_records` beat task (index on `created_at`).

### extraction_run — W1
One extraction pass with fixed method/config; reprocessing creates a new run, never overwrites. FKs `document_id`, `job_attempt_id unique null`. Columns: `pipeline_version`, `methods text[]`, `provider`, `model_id`, `model_version`, `prompt_version` (nullable for rules-only), `params jsonb`, `raw_output jsonb` (provider-specific), `status check in (completed, partial, failed)`. `job_attempt_id` is unique: a duplicate delivery can never create a second run for one attempt. Index `(document_id, created_at desc)`.

### extracted_field — W1
Prediction for one scalar field; immutable after insert. FK `extraction_run_id`. Columns: `field_name` (contract_number, contract_date, customer, contractor, total_amount, currency, completion_deadline), `value_type check in (string, date, decimal, party, currency, deadline)`, `raw_value`, `normalized_value`, `normalized_decimal numeric(20,4)`, `normalized_date date`, `method check in (rule, ocr, llm, vlm)`, `rule_id`, `uncalibrated_confidence numeric(5,4)`, `evidence_status check in (located, unlocated, not_applicable)`. Unique `(extraction_run_id, field_name)`; multi-valued data goes to dedicated tables (boq_line).

### field_evidence — W1
Where a value came from. FKs `extracted_field_id null`, `boq_line_id null` (CHECK exactly one), `document_page_id`. Columns: `bbox numeric[4]`, `text_span`, `char_start`, `char_end`, `source check in (text_layer, ocr, vlm)`. Indexes on both nullable FKs.

### field_review — W1
Append-only human decisions. Identity is **`(document_id, field_name)`** with a monotonically increasing `seq` (unique together), so reviews survive reprocessing; `extracted_field_id` records which run's prediction the reviewer looked at. Columns: `action check in (approve, correct, reject)`, `corrected_value`, `resulting_value` (effective value after the review: prediction for approve, corrected for correct, NULL for reject), `reason_code check in (ocr_error, wrong_value, wrong_field, formatting, other)`, `comment`, `reviewer` (free text until auth), `created_at`. The application never updates rows. Current value = the review with the highest `seq`, else the normalized prediction; a new prediction that differs from a reviewed value is surfaced as `candidate_value`.

### boq_line — W2/W3
Structured BoQ row. FKs `extraction_run_id`, `document_page_id`. Columns: `row_index`, `row_kind`, `item_code`, `description`, `unit_raw`, `unit_normalized`, `quantity`, `unit_price`, `line_total` (numeric), the verbatim `quantity_raw`, `unit_price_raw`, `line_total_raw`, `section`, `method`, `table_mode`, `parse_flags`, `row_bbox`, `cells jsonb` (column → text + bbox). Unique `(extraction_run_id, row_index)`.

### validation_run — W2
One deterministic validation of a project (`POST /projects/{id}/validate`). FK `project_id`. Columns: `status check in (running, completed, failed)`, `rules_version`, `config jsonb`, `inputs_hash`, `counts jsonb`, `error`, `created_at`, `finished_at`. Index `(project_id, created_at DESC)`. Runs are serialized per project by an advisory lock.

### validation_finding — W2
Deterministic (or model-labelled) issue belonging to one run. FKs `validation_run_id`, `project_id`, `document_id null`. Columns: `category check in (missing, arithmetic_mismatch, unsupported_value, document_inconsistency, requires_review, rule_error)`, `severity check in (info, warning, error)`, `rule_id`, `subject_key` (stable identity across runs; unique with the run), `provenance check in (rule, model)`, `explanation`, `expected`, `actual`, `details jsonb`, `affected_fields`, `affected_lines`, `evidence jsonb`, `fingerprint` (hash of the operands; identical fingerprint carries the previous status over), `status check in (open, confirmed, dismissed, resolved_by_correction)`, `version int` (optimistic concurrency for PATCH), `previous_finding_id`, timestamps. Link tables `validation_finding_field(finding_id, extracted_field_id)` and `validation_finding_boq_line(finding_id, boq_line_id)`. Indexes `(project_id, created_at)`, `(validation_run_id, status)`, `(validation_run_id, created_at DESC, id DESC)` (0009).

### finding_event — W2
Append-only history of a finding: `finding_id`, `seq` (unique together), `event_type check in (created, status_changed, carried_over, auto_resolved, comment)`, `from_status`, `to_status`, `actor`, `comment`, `created_at`. Nothing in the findings tables is ever deleted.

### Not tables (yet)
There is no `document_chunk`, `conversation` or `tool_execution` table: chunks live only in Qdrant (`project_docs`, point payload carries `project_id`, `doc_id`, `page_no`, `language`, `index_version`, `extraction_run_id`), and the assistant's tool trace is an optional JSONL file plus `llm_call_ledger` rows. LangGraph checkpoints are owned by `langgraph-checkpoint-postgres` in the separate schema `langgraph_checkpoints` (created on first use, not by Alembic).

## Research tables — W2

Protocol: [RESEARCH_DESIGN.md](RESEARCH_DESIGN.md), [ANALYSIS_PLAN.md](ANALYSIS_PLAN.md). Rules for this section: research rows are never deleted by the application; rows marked *append-only* are insert-only (DB trigger rejects UPDATE/DELETE); rows marked *immutable after freeze* reject UPDATE once the referenced dataset/config is frozen. Path A and Path B rows are separated by `experiment_config.path` and are never aggregated together (ADR-003).

### research_dataset
Columns: `name`, `version int`, `kind check in (pilot, final, synthetic)`, `hosted_use_permitted bool not null default false` (R25: may this dataset's text be sent to a hosted API), `coverage_rules jsonb null` (manifest caps `max_per_project`, `max_per_template`; defaults 5 and 10 when null; migration 0015), `frozen_at`, `content_hash char(64)` (manifest hash; includes each sample's `source_project`/`template_id` and `coverage_rules` when present). Unique `(name, version)`. Frozen datasets reject child inserts/updates. Pilot and final are **separate datasets** (R24).

### research_sample
One base excerpt (30 final + 5 pilot). FK `dataset_id`. Provenance columns (R24): `origin check in (public, permission_granted, synthetic)`, `source_doc_ref` (manifest id), `source_project text null`, `template_id text null` (0015; RD 4.1 coverage identity, required for kind final|synthetic at validation, NULL allowed for pilot and pre-0015 rows), `source_doc_group text not null` (procurement/source document identity; one group may appear in only one dataset of kind pilot|final — checked at freeze), `provenance_url`, `source_file_sha256 char(64)`, `obtained_at date`, `license_note text not null`, `anonymized_by`, `anonymization_status check in (pending, done, not_needed)`, `text_verified_by`, `text_verified_at`. Design columns: `doc_type check in (contract, boq)`, `selection_rank int` (position in the deterministic candidate order), `status check in (candidate, provenance_ok, text_verified, labeled, adjudicated, locked, excluded)`, `excluded_reason`. Unique `(dataset_id, source_doc_ref)`; index `source_doc_group`.

**Coverage rule (RD 4.1), checked by `validate_dataset` for kind final|synthetic:** every sample has `source_project` and `template_id`; at least 3 distinct projects over the set; at least 2 distinct templates per doc type; at most `max_per_project` (default 5) excerpts per project and `max_per_template` (default 10) per template, each counted per doc type. Issue codes: `missing_source_project`, `missing_template_id`, `too_few_projects`, `too_few_templates`, `project_cap_exceeded`, `template_cap_exceeded`. `qurylys-research validate` prints the projects × templates × doc type table and the A/B agreement table on stderr and the same data as JSON (`coverage`, `agreement`) on stdout.

### sample_variant
One condition text. FK `sample_id`. Columns: `condition check in (RU_STANDARD, RU_VARIANT, KZ_STANDARD, KZ_VARIANT, MIXED_STANDARD, MIXED_VARIANT)`, `language check in (ru, kk, mixed)`, `terminology check in (standard, variant)`, `text not null`, `text_sha256`, `construction_method check in (original, bilingual_original, human_translation, mt_postedited, glossary_substitution, mixed_rule)`, `substitution_log jsonb` (per span: glossary_term_id, lemma, surface, char offsets), `substitution_count int`, `segment_language_map jsonb` (MIXED only: segment index → ru|kk), `invariants_passed bool`, `verified_by`, `verified_at`. Unique `(sample_id, condition)`. Immutable after dataset freeze.

### glossary / glossary_term
`glossary`: `name`, `version`, `sha256`, `frozen_at`; unique `(name, version)`. `glossary_term`: FK `glossary_id`; `concept_key`, `language check in (ru, kk)`, `standard_form`, `variant_form` (exactly one per concept × language), `field_scope text[]`, `category check in (role_label, document_label, field_label, boq_header, unit)`, `attestation text not null`, `valid_a bool`, `valid_b bool` (annotator equivalence ratings), `status check in (candidate, accepted, rejected)`. Unique `(glossary_id, concept_key, language)`. `research_dataset.glossary_id` FK.

### gold_line — BoQ only
Gold line identity used for matching (R3). FK `sample_id`. Columns: `line_key text` (e.g. `L01`), `row_order int`, `item_code_canonical text not null`. Unique `(sample_id, line_key)`, unique `(sample_id, row_order)`.

### gold_label — append-only (R23)
Every individual label by every person. FKs `sample_id`, `sample_variant_id null` (set only for condition-specific fields such as BoQ `description`), `supersedes_id null → gold_label`. Columns: `field_name`, `line_key text not null default ''` (`''` for contract fields), `annotator text not null`, `role check in (A, B, adjudicator)`, `raw_value text`, `canonical_value text`, `accepted_forms text[]` (party name cores as they appear in the condition texts), `flag check in (value, not_present, ambiguous)`, `rationale text` (required for adjudicator), `guideline_version`, `normalization_sha256`, `supporting_span text null`, `span_char_start int null`, `span_char_end int null` (0015; check: offsets both null, or both set with `supporting_span` not null and `0 <= start < end`), `created_at`. **Supporting span (RD 7):** every live label with `flag = value` (any role) must carry `supporting_span`, verbatim in the verified text it refers to: the label's own condition text when `sample_variant_id` is set (BoQ `description`), otherwise the base excerpt text (`RU_STANDARD`). With offsets, `text[start:end]` must equal the span exactly; without, the span must occur in the text. `not_present` and `ambiguous` labels need none. Codes: `missing_span`, `span_not_in_text`, `span_offset_mismatch`; they block freeze. The span fields are part of the gold-set hash (appended to the label history entry only when a span is present, so span-less pre-0015 hashes are unchanged). Blind A/B is enforced by the API (an annotator cannot read the other role's labels for the item until both exist). The system never writes labels on a person's behalf.

### gold_annotation — resolved gold
One reference unit per (sample, [variant], field, line). FKs `sample_id`, `sample_variant_id null`, `label_a_id`, `label_b_id`, `adjudication_label_id null` (all → gold_label). Columns: `field_name`, `line_key text not null default ''`, `canonical_value`, `accepted_forms text[]`, `not_present bool`, `status check in (pending, agreed, adjudicated, excluded)`, `excluded_reason`, `locked_at`. Unique index on `(sample_id, coalesce(sample_variant_id, '00000000-0000-0000-0000-000000000000'), field_name, line_key)`. Only `agreed`/`adjudicated` rows are scored; `excluded` (decided before freeze) removes the unit for all conditions. Immutable after `locked_at`.

### experiment_config — immutable rows (R4, R25, R29)
A config row is never edited once any run references it; changes create a new row with `derived_from_id`. Columns: `name`, `path check in (A, B)`, `derived_from_id null → experiment_config`, `status check in (draft, frozen, superseded)`, `provider`, `model_id` (exact snapshot), `model_version` / `model_digest` (Ollama digest, quantisation), `is_hosted bool`, `hosted_opt_in bool not null default false`, `params jsonb` (temperature, top_p, max_tokens, num_ctx, output_mode, think, retry policy), `prompt_version`, `prompt_template_text jsonb not null` (exact template text per doc_type), `prompt_sha256`, `output_schema jsonb`, `schema_sha256`, `glossary_id`, `normalization_sha256`, `scoring_sha256`, `analysis_plan_sha256`, `call_order_seed bigint`, `model_seed bigint`, `bootstrap_seed bigint`, `bootstrap_resamples int default 2000`, `repetitions int default 3`, `budget_cap_usd numeric(10,4)`, `software_versions jsonb`, `freeze_manifest jsonb`, `freeze_sha256 char(64)`, `frozen_at`, `frozen_by`. Unique `(name, prompt_version, model_id)`.

### experiment_run (R4)
FKs `config_id`, `dataset_id`. Columns: `kind check in (pilot, final)`, `status check in (planned, in_progress, paused, completed, incomplete, failed, cancelled)`, `failure_reason`, `planned_calls`, `terminal_calls`, `model_failed_calls`, `infra_failed_calls`, `cost_usd numeric(10,4)`, `started_at`, `finished_at`. Constraints (trigger + service): `kind = pilot` requires dataset kind pilot; `kind = final` requires dataset kind final, config `status = frozen`, and a completed pilot run on a config in its `derived_from` chain. **Partial unique index `(config_id) where kind = 'final' and status <> 'cancelled'`** — one analysed final run per frozen config. Two experiments (E1 hosted, E2 local) = two configs, two final runs (R27). Index `status`.

### model_call — one planned research call
Rows pre-created at schedule time so counts are exact. FKs `experiment_run_id`, `sample_variant_id`, `terminal_attempt_id null → llm_call_ledger`. Columns: `repetition_index smallint`, `order_position int`, `model_seed_used bigint`, `rendered_prompt_text text` (R29: exact payload text sent), `rendered_prompt_sha256`, `status check in (pending, started, terminal)`, `claim_token` (fencing token of the worker that owns the call, 0005), `attempts smallint default 0` (R30), `outcome check in (ok, invalid_json, schema_error, infra_failure) null`, `failure_kind check in (none, model, infra) null` (R30), `finish_reason`, `raw_text` (terminal attempt output, immutable), `parsed_output jsonb`. **Unique `(experiment_run_id, sample_variant_id, repetition_index)`**; unique `(experiment_run_id, order_position)`. Model failures are never retried; infra failures retried per frozen policy, each attempt a ledger row.

### llm_call_ledger — append-only, ALL model calls (R5, R30)
One row per provider attempt for every purpose, hosted or local; UPDATE/DELETE/TRUNCATE are rejected by triggers. Columns: `purpose check in (extraction, research, chat, embedding, other)`, `model_call_id null`, `experiment_run_id null`, `project_id null`, `provider`, `model_id`, `is_hosted bool`, `attempt_no smallint`, `outcome check in (ok, model_failure, infra_failure, budget_refused)`, `failure_kind check in (model, infra) null`, `error`, `input_tokens`, `output_tokens`, `cost_usd numeric(10,6)`, `latency_ms`, `config jsonb`, `created_at`. BudgetGuard: spent = Σ `cost_usd` over hosted rows + open reservations; refuses a call if spent + the call's cost upper bound would exceed the cap (`QURYLYS_HOSTED_LLM_BUDGET_USD`, default 3). Indexes `(is_hosted, created_at)`, `model_call_id`, `(experiment_run_id, attempt_no, created_at)` (0009).

### llm_budget_reservation
Cross-process hosted-budget reservation (API and every worker), written by BudgetGuard under a transaction-scoped advisory lock: `purpose`, `provider`, `model_id`, `estimate_usd >= 0` (token budget upper bound, see SYSTEM_ARCHITECTURE section 5), `created_at`, `expires_at`, `released_at`. Open = `released_at IS NULL AND expires_at > now()`; expired rows are ignored (a crashed process cannot lock the budget forever). Partial index on `expires_at` for open rows.

### field_score
Recomputable from model_call + gold_annotation. FKs `model_call_id`, `gold_annotation_id`. Columns: `field_name`, `line_key text not null default ''` (R3), `match_method` (`item_code`, `order`, `unmatched_gold`, `spurious` for BoQ lines; `n/a` for contracts), `predicted_raw`, `predicted_normalized`, `expected_normalized`, `grounded bool null`, `is_correct bool`, `error_category check in (none, missing, incorrect, wrong_field, hallucinated, invalid_json, infra_failure)`, `scoring_version`, `scoring_sha256`. Unique `(model_call_id, field_name, line_key, scoring_version)`. Category rules: RESEARCH_DESIGN §10.

### analysis_run
One execution of the frozen analysis plan. FK `experiment_run_id`. Columns: `analysis_plan_sha256`, `scoring_version`, `bootstrap_seed`, `bootstrap_resamples`, `code_commit`, `variant check in (ALL, EXCL_INFRA)`, `export_manifest jsonb` (file → sha256, row count), `created_at`. Re-running with identical inputs must reproduce identical export hashes.

## Retention

Originals and research raw outputs: kept for the life of the project/thesis. Derived renders/crops: regenerable cache. Logs: no document content. Research exports reproducible from DB + frozen config hashes.

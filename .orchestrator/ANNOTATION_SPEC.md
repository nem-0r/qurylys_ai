# Product annotation & evaluation (Lab → «Разметка») — spec v1

Owner request (2026-11-11): label documents on the site "как делают в продакшене", measure real accuracy.
Writers: backend = Claude subagent (backend/**), UI = Codex (web/**), guidelines = docs-writer.

## Non-negotiables
- SEPARATE from research gold (`research_*`, `gold_label`): different tables, never mixed (CLAUDE.md Path A/B rule).
  Product eval is about product documents (PDF -> pipeline). Research gold stays untouched.
- Append-only: annotation rows are never updated/deleted (DB trigger like gold_label); corrections add a row with
  `supersedes_id`. Adjudication is a row with role `adjudicator` + mandatory rationale.
- BLIND mode (default for test sets): the annotator UI/API must NOT return system-extracted values, BoQ lines,
  findings or confidence for that document. ASSISTED mode (pre-labelling) may show them; every label records
  `mode`, and metrics on assisted labels are reported separately and flagged as biased.
- Never fabricate labels/metrics; a metric is only computed from resolved gold (A=B agreement or adjudicator).
- No hosted LLM. No real document text in git (labels live in the local DB only; exports go to var/).

## Concepts
- **AnnotationTask**: name, project_id, doc set (list of document ids), schema (`contract_v1` | `boq_v1`),
  mode (`blind` | `assisted`), guideline_version, created_at, status (open/closed). Frozen doc set after creation.
- **Assignment**: (task, document, annotator name, role A|B). Annotator identity = free-text name entered in UI
  (single-tenant MVP; no auth), stored as is.
- **AnnotationLabel** (append-only): task_id, document_id, annotator, role (A|B|adjudicator), field_name,
  line_key ("" for document fields), flag (value | not_present | ambiguous), raw_value (as printed),
  canonical_value (normalized by the SAME product normalizers), evidence (page_no + optional bbox drawn/clicked in
  the PDF viewer, optional text span), mode, guideline_version, rationale (required for adjudicator), supersedes_id,
  created_at, submitted (bool). Metrics use the latest SUBMITTED label per (task, doc, annotator, field, line_key).

## Schemas
- `contract_v1` fields: contract_number, contract_date, customer, contractor, total_amount, currency,
  completion_deadline. Same value types/normalizers as extraction (party core form, Decimal, ISO date,
  deadline JSON).
- `boq_v1`: annotator labels a SAMPLE of lines, not the whole estimate: the task stores, per BoQ document, a
  deterministic sample of K pages (default 2, seeded) and the annotator labels every item line on those pages:
  item_code, description, unit, quantity, unit_price, line_total (+ row kind item/section/subtotal/total).
  line_key = "p{page}:r{n}" in reading order. Matching gold lines to extracted lines reuses
  evaluation/boq_matching.py where possible (code, then position/description).

## Agreement & gold resolution (reuse research/gold.py logic via a pure shared helper if needed)
- Per unit (doc, field, line_key): adjudicator latest wins; else A and B agree on (flag, canonical) -> resolved;
  else `disputed` (adjudication queue); `ambiguous` -> excluded from scoring.
- Percent agreement per field and Cohen's kappa for categorical (currency, unit, not_present decision).

## Metrics (POST /eval/tasks/{id}/score)
- Compare resolved gold with the LATEST extraction run of each document (or a chosen run id). Per field:
  TP exact canonical match; FP wrong value or value where gold not_present; FN not_found where gold has value;
  TN both absent. Precision, recall, F1, accuracy, Wilson 95% CI, n. BoQ: per column on matched lines +
  line-matching recall. Report rule vs rule+llm separately if both run types exist.
- Score runs are stored append-only with versions (task id, run ids, rules_version, normalizer hash, created_at).
- Export: GET /eval/tasks/{id}/export -> JSONL of resolved gold + per-field errors (local only).

## API (prefix /api/v1/eval) — contract for Codex
- `POST /tasks` {name, project_id, document_ids[], schema, mode, guideline_version} -> Task
- `GET /tasks?project_id=` -> Task[] with progress {docs, labelled_by_A, labelled_by_B, disputed, resolved}
- `GET /tasks/{id}` -> Task + documents[] {document_id, filename, doc_type, pages, assignments[], status}
- `POST /tasks/{id}/assignments` {document_id, annotator, role}
- `GET /tasks/{id}/documents/{doc_id}/form?annotator=&role=` -> schema fields + this annotator's latest labels
  (+ system values ONLY if mode=assisted) + sampled pages for boq
- `POST /tasks/{id}/documents/{doc_id}/labels` {annotator, role, labels[], submit: bool} -> saved rows
  Once this assignment has submitted labels, a changed draft (`submit=false`)
  returns 409 `assignment-already-submitted` without appending any label. Empty
  or identical draft retries return 201 `{saved:[],submitted:true}`. Deliberate
  append-only corrections require `submit=true`. The submission check shares the
  task/document transaction lock with final publication; a waiting stale draft
  sees the committed submission. UI locks on this conflict, refreshes its form
  and says the rejected draft was not saved, including when refresh fails.
- `GET /tasks/{id}/disputes` -> units with A/B values + evidence
- `POST /tasks/{id}/adjudications` {annotator, unit, flag, raw_value, rationale, expected_basis: {a_id, b_id, adjudication_id}}
  All three basis keys are required nullable label UUIDs. For a disputes-list item,
  send its A/B label IDs (null if absent) and adjudication_id=null. Replacing a prior
  adjudication requires its current ID too. Missing basis is 422; a changed basis
  is 409 `adjudication-basis-changed`, with no decision appended. Assignment,
  label publication and adjudication serialize on the task/document membership
  row through commit. The client retains the draft, refreshes disputes and requires
  explicit review before retrying; a failed refresh keeps submission blocked.
- `GET /tasks/{id}/agreement` -> per-field percent agreement, kappa, n
- `POST /tasks/{id}/score` {method_filter?} -> ScoreRun ; `GET /tasks/{id}/scores` -> ScoreRun[]
- `GET /tasks/{id}/export`
Errors: problem+json like the rest of the API. Same auth/BFF as the rest.

## UI (Codex) — Lab page gets a tab «Разметка / Белгілеу»
1. Task list + create task (project, documents with checkboxes, schema, mode, guideline version).
2. Annotator workspace: name+role picker; PDF viewer left (reuse existing viewer; click/drag to attach evidence
   page/bbox); form right: per-field value + «нет в документе» + «неоднозначно»; BoQ sample: editable line grid
   for the sampled pages. Save draft / Submit. Keyboard-first, RU/KK, dd.mm.yyyy, space thousands.
   BLIND mode: no system values anywhere on this screen.
3. Disputes / adjudication: side-by-side A vs B with evidence, rationale required.
4. Agreement + metrics: per-field table (precision/recall/F1 + CI + n), kappa; banner when gold is incomplete or
   labels were assisted.
5. Link to guidelines doc.

## Guidelines
- `docs/ANNOTATION_GUIDELINES.md` (Russian, with KK terms), version `ag-1`: per-field rules + examples + edge cases.

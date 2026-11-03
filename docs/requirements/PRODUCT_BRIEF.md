# Qurylys AI — Product Brief (condensed source of truth for agents)

Bilingual (Russian/Kazakh) construction document intelligence & research platform.
AI-assisted, NOT a certified engineering/legal review system. Human makes final decisions.

## Users
- Expert reviewer (construction engineer / estimator): uploads contract + BoQ, reviews extracted fields, resolves findings.
- Researcher: runs controlled LLM extraction experiments (thesis: effect of RU–KZ terminology variation on field-level accuracy).
- Single-user local MVP; no auth yet (must be documented as unsafe for public exposure).

## Documents
- Contract fields: contract_number, contract_date, customer, contractor, total_amount, currency, completion_deadline.
- BoQ line fields: item_code, description, unit, quantity, unit_price, line_total.
- Languages: ru, kk, mixed. Digital PDFs first; scans later (OCR).

## Core scenarios
1. Project workspace: create project, upload contract + BoQ PDFs, watch async processing status.
2. Document Analyzer (central screen): split view — left: original PDF (page nav, zoom, real evidence highlights from stored bbox); right: extracted fields with value, type, extraction method (rule/ocr/llm/vlm), validation status, source ref, review history; actions: Approve, Edit (append-only correction with reason), Show source, Reprocess.
3. Validation: findings grouped by Missing / Arithmetic mismatch / Unsupported value / Document inconsistency / Requires expert review. Each: severity, explanation, evidence, affected fields, rule or model provenance, review status. Contract vs BoQ difference is NOT automatically an error (VAT, scope, reserves).
4. AI Assistant: chat with visible tool-execution trace (which tool, args, result), source references, errors. No hidden chain-of-thought shown. Deterministic tool results visually distinct from model text.
5. Research Lab: datasets, completeness indicators, 6 conditions (RU/KZ/MIXED × STANDARD/VARIANT), experiment config (model, prompt version, params, frozen flag), run status (planned/pilot/in_progress/completed/failed/incomplete), per-field/per-condition accuracy with 95% bootstrap CI, error categories (missing, incorrect, wrong_field, hallucinated, invalid_json), raw prediction inspector, CSV/JSON export.
6. Model Lab (later): compare direct PDF / OCR / local VLM / hosted on measured metrics.

## Hard rules
- Never display fabricated metrics or results. Empty/planned states must look like empty states.
- Raw model outputs and originals immutable; corrections append-only.
- Deterministic-first; arithmetic with Decimal, never LLM.
- Hosted LLM opt-in only; budget ≈ $20.

## Evidence coordinates contract (backend → frontend)
bbox = [x0, y0, x1, y1] in PDF points, origin top-left of the page as displayed (rotation already applied), plus page width/height in points. Frontend scales by rendered_width / page_width.

## Planned API (v1, subject to change; see docs/API_CONTRACTS.md when written)
GET/POST /api/v1/projects · GET /api/v1/projects/{id}
POST /api/v1/projects/{id}/documents (multipart) → {document_id, job_id}
GET /api/v1/documents/{id} · /pages · /fields · /jobs · /file (original PDF)
POST /api/v1/documents/{id}/fields/{field_id}/reviews {action: approve|correct, value?, reason?}
GET /api/v1/projects/{id}/findings
POST /api/v1/projects/{id}/chat
/api/v1/research/experiments …
Job statuses: PENDING, QUEUED, PROCESSING, COMPLETED, PARTIALLY_COMPLETED, FAILED, CANCELLED, RETRYING.

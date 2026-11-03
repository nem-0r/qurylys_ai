> Historical W1-12 report. Current API requests use port 8001 and the preview runs on 3101; see [CHAT-SMOKE.md](./CHAT-SMOKE.md).

# W1-12 verification — 2026-11-03

All implementation changes are within `web/`. No commit created. The workspace contains concurrent backend changes which were left untouched.

## Commands and results

- `npm run lint` — exit 0, no warnings.
- `npm run typecheck` — exit 0; includes live and mock code paths.
- `npm test` — exit 0, 55 tests across 5 files. Includes exact decimal formatting beyond JS safe-integer precision, RFC 9457 parsing/fallback, cursor traversal, upload idempotency header, and every job terminal/nonterminal polling state.
- `npm run build` — exit 0, all 9 routes generated; also verified a build with `NEXT_PUBLIC_USE_MOCKS=false NEXT_PUBLIC_API_URL=http://localhost:8001`.
- `API_URL=http://localhost:8001 node scripts/smoke-api.mjs` — passed: 201 project creation, 202 upload, 202 idempotent replay with same document ID, 409 duplicate with existing ID, 200 job lookup and original PDF with `%PDF-` header.

Port 8000 was already occupied by an unrelated API (OpenAPI title: Barbershop Booking System). This repository's existing virtualenv was used to run `qurylys.api.main:app` on 8001; database readiness returned `ok`. Storage was directed to ignored `web/.smoke-storage`, and Python bytecode writes were disabled. The frontend's default API URL remains localhost:8000, with an environment override available.

## Processed real fixture

Created project `01a1a1ee-f20a-77eb-9867-a3c76d67816b` and uploaded `datasets/synthetic/contract_ru.pdf`:

- Document: `01a1a1ee-f225-7003-ba12-3a0a01ee4de4`
- Job: `01a1a1ee-f22e-74ad-8b4f-d46f67bd10fd`
- Upload response: **202**, initial status **QUEUED**.
- Called `process_document(job_id)` synchronously using the backend virtualenv, with matching storage environment; returned `completed`.
- Job lookup: **200 COMPLETED**, attempts 1, no error.
- Pages: **200**, page 1 dimensions 595 × 842 points.
- Fields: **200**, seven fields with real text-layer evidence. `total_amount.current_value` is the exact string `"1250000.00"`; its bbox is `[56, 239.92, 452.63, 253.3]` on page 1. Formatter output is `1 250 000,00` (NBSP grouping).
- Original: **200 application/pdf**, 56,495 bytes.
- Approve amount with `expected_seq: 0`: **201**, resulting value `"1250000.00"`, sequence 1.
- Correct with stale `expected_seq: 0`: **409 application/problem+json**, title `Review conflict`, detail `The field was reviewed since you loaded it`, latest sequence 1.
- Upload identical file with a fresh key: **409**, `existing_id` points to the document above.

A second project/document from the repeatable smoke script remains QUEUED as expected without a Celery worker. No synthetic processing progress was invented.

## Gaps

Browser automation was unavailable: native Chrome and Safari control were denied; no in-app browser was available. Therefore live visual confirmation of the job badge, pdf.js canvas and highlight rendering could not be completed. Backend PDF/pages/fields/evidence responses and geometry unit tests passed, but these do not establish browser rendering. A dev-server attempt also hit an environment FSEvent-stream error; production builds succeeded.

The actual backend mounts projects, documents and jobs only. Findings, assistant and research remain provisional and show errors in live mode; their explicit mock mode remains usable.

To repeat the API smoke, run the backend then `cd web && API_URL=http://localhost:8001 node scripts/smoke-api.mjs`. For manual UI verification use `NEXT_PUBLIC_USE_MOCKS=false NEXT_PUBLIC_API_URL=http://localhost:8001 npm run build`, then `npm start` on port 3000 (the backend's default allowed origin). Open the project, upload a PDF, observe QUEUED, then run the returned job synchronously with the backend's storage setting and verify the completion link, field values and source highlights.

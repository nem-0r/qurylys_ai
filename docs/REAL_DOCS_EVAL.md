# Public construction document product test — 2026-11-06

**Product test on public documents, NOT thesis evidence.** Reuse rights and independent gold labels remain pending. No real-document accuracy estimate is available. Field presence, pipeline success, geometric evidence location and numeric completeness are separate observations.

**Reading this report:** the opening results describe the preserved initial baseline.
The section “Reprocess after backend fixes — 2026-11-07” records the later comparison:
zero failed jobs, with 28 completed and 14 partial estimate jobs. Neither snapshot
measures independent real-document accuracy or establishes the behavior of later code.
Historical snapshots below have not been recomputed.

Initial baseline API snapshot: `2026-11-06T14:21:10.760758+00:00`; 101 documents, 0 metric-collection API errors. All 101 uploads accepted and all jobs terminal: 77 COMPLETED, 8 PARTIALLY_COMPLETED, 16 FAILED. All 55 contract jobs completed; among 42 estimate/BoQ files 18 completed, 8 were partial and 16 failed. Four other files completed. These outcomes expose work still required before claiming real-layout readiness.

## Method, provenance and limits

- Public unauthenticated sources only; no login, captcha/paywall bypass or TLS verification bypass. Public old.goszakup.gov.kz cards specify a 5 second robots crawl delay; the collector uses 5.1 seconds for procurement hosts and 1.1 seconds elsewhere. Redirects are checked explicitly; stop a host on 403/429. The collector log contains 223 responses 200 and 2 robots responses 404, no 403/429. Additional discovery requests are recorded separately.
- www.gov.kz `/uploads/` is disallowed by robots and excluded. satypalu.gov.kz and procurement.gov.kz failed local certificate verification and were skipped. v3bl.goszakup.gov.kz and ecoportal.kz robots return 404; zakup.sk.kz and meks.zakup.sk.kz return SPA HTML without robots directives. No automation prohibition or reuse grant was found on the inspected public landing pages; this is not a reuse permission.
- 101 unique PDFs, 102698640 original bytes and 4488 source pages. All manually collected files/provenance are in gitignored `var/real_docs/`; originals are mode 0400, SHA256-deduplicated and reverified. API uploads create the requested backend-managed immutable storage copies. No original was edited. `MANIFEST.collected.jsonl` retains the initial classification; `CLASSIFICATION_AUDIT.json` records 4 later relabels without changing file bytes.
- Classification and language guesses use local heading/table/text heuristics, not independent reviewers. The contracts include 35 supplementary-agreement candidates and 20 primary-contract candidates. Some supplementary agreements legitimately omit fields. The 4 reference/project-package distractors are excluded from the 42 estimate denominator; their initial API routing can remain `boq` because they were uploaded before classification correction.
- Exactly one hosted-disabled project, sequential API 8001 uploads, stable SHA-derived Idempotency-Key, requested methods `["rule"]` for 101 jobs. Automatic OCR was used in 7 persisted runs. Existing project-attributed LLM ledger has 0 entries (0 hosted); no Ollama calls, hosted document processing, model download, freeze or gold creation.
- `backend/scripts/real_docs_eval.py` makes GET requests only to fixed loopback 8001, disables redirects/proxies, verifies project/document/job ownership, follows findings pagination pinned to one run, and retains only allowlisted ids/classifications/counts/field names/timings. Values, names, identifiers from source documents, raw exception messages and document text are not saved in reports.
- Public results here are exploratory product diagnostics. Source/project/template dependence, supplementary agreements, uneven language coverage, scan selection and the absence of gold prevent population accuracy or language-effect claims. No tuning of this corpus may later be called an untouched holdout.

## Source and coverage tables

| Download host | PDFs | Contract | Estimate/BoQ | Other | Source pages |
| --- | --- | --- | --- | --- | --- |
| ecoportal.kz | 8 | 0 | 7 | 1 | 1797 |
| meks.zakup.sk.kz | 21 | 0 | 21 | 0 | 1234 |
| v3bl.goszakup.gov.kz | 55 | 55 | 0 | 0 | 698 |
| zakup.sk.kz | 17 | 0 | 14 | 3 | 759 |

Public cards/registries on Goszakup link to v3bl attachments. MEKS provenance also retains the public announcement and public application-metadata endpoint. Samruk/ecoportal files discovered by indexed download URL may have no recovered landing card; the manifest explicitly records this limitation. Reuse terms are `not stated` for all 101 files. No DOCX/XLSX/ZIP/image-only files were collected, so other-format coverage is untested.

| Source type guess | Source language guess | n | Complete | Partial | Failed |
| --- | --- | --- | --- | --- | --- |
| contract | kk | 7 | 7 | 0 | 0 |
| contract | mixed | 48 | 48 | 0 | 0 |
| boq | ru | 37 | 14 | 7 | 16 |
| boq | mixed | 5 | 4 | 1 | 0 |
| other | ru | 1 | 1 | 0 | 0 |
| other | kk | 1 | 1 | 0 | 0 |
| other | mixed | 2 | 2 | 0 | 0 |

There are no RU-only contract candidates or KK-only estimate candidates in this selection. Backend detected language across all 101: 60 mixed, 25 ru, 16 unknown. All 16 unknown documents had failed jobs with rolled-back results; do not score them as language-classifier mistakes. Differences between local language guesses and backend labels are diagnostics, not gold disagreements.

| Type | n | Source pages | Persisted page records | Scanned flags | Median elapsed s | Max elapsed s |
| --- | --- | --- | --- | --- | --- | --- |
| contract | 55 | 698 | 698 | 0 | 1.453 | 7.623 |
| boq | 42 | 3732 | 1503 | 20 | 6.505 | 57.897 |
| other | 4 | 58 | 58 | 0 | 1.483 | 2.602 |

Overall elapsed median 1.855 s, max 57.897 s, n 101; this is job creation to finish including queue time, not CPU-only processing or a controlled benchmark. Failed attempts can end quickly without usable output. Source pages 4488 vs persisted page records 2259 reflect caps and failed transactions; the remaining 2229 pages are not successful OCR/extraction. Local low-text-page heuristic found 41 candidates, while the backend retained 20 scanned-page flags. Blank/cover pages and rolled-back files prevent treating either count as scan gold. No CER/WER was measured. Per-page OCR completion is unavailable through the current API; OCR evidence and persisted run methods are observations only.

## Contract fields and evidence

| Field | Present /55 | Not found /55 | Present + located |
| --- | --- | --- | --- |
| contract_number | 37 | 18 | 37 |
| contract_date | 55 | 0 | 55 |
| customer | 0 | 55 | 0 |
| contractor | 1 | 54 | 1 |
| total_amount | 55 | 0 | 55 |
| currency | 5 | 50 | 5 |
| completion_deadline | 1 | 54 | 1 |

All 55 contract jobs completed and field rows were available, but completion does not mean completeness or correctness. In particular, 55 located `total_amount` values are not 55 verified correct totals. A first 17-document local marker diagnostic found state-institution wording and currency markers in 17/17, expanded LLP forms in 10/17, supplier roles in 15/17 and annex-deadline references in 5/17. These prove relevant source shapes exist, not that every absent field is extractable or every proposed rule will be correct.

| Heuristic subtype | n | contract_number | customer | contractor | currency | completion_deadline |
| --- | --- | --- | --- | --- | --- | --- |
| primary_contract_candidate | 20 | 20 | 0 | 1 | 0 | 1 |
| supplementary_agreement_candidate | 35 | 17 | 0 | 0 | 5 | 0 |

Across all document types, 196 present allowlisted contract-field outputs have located evidence. This tests source geometry availability, not semantic correctness. Existing DB methods contain 591 rule-field rows and 4 OCR-field rows, including null rows; do not confuse 595 persisted field rows with 196 present outputs.

## BoQ output and position-code layout

| Estimate subtype (heuristic) | n | Complete | Partial | Failed | Zero persisted rows |
| --- | --- | --- | --- | --- | --- |
| Estimate subtype unresolved | 15 | 4 | 3 | 8 | 14 |
| Local estimate candidate | 19 | 8 | 4 | 7 | 11 |
| Object/summary estimate candidate | 2 | 2 | 0 | 0 | 2 |
| Quantity statement candidate | 6 | 4 | 1 | 1 | 5 |

These subtypes combine public attachment metadata and local headings. The 15 unresolved files are not assumed to be item-level estimates; no independent template/layout labels exist. Totals-only estimates and resource statements require different output schemas from item-level quantity tables.

| Estimate job status | n | Zero persisted rows | Rows | Rows with quantity + unit_price + line_total |
| --- | --- | --- | --- | --- |
| COMPLETED | 18 | 11 | 6689 | 0 |
| PARTIALLY_COMPLETED | 8 | 5 | 5191 | 363 |
| FAILED | 16 | 16 | 0 | 0 |

Estimate/BoQ files yielded 11880 rows (8174 item-labelled rows); only 363 rows have all 3 normalized numeric values, which still does not establish correctness.6086 item rows have a nonempty `item_code`; code semantics are unverified.32/42 estimate files have zero persisted rows: 16 failed transactions, 11 completedjobs and 5 partialjobs. Totals-only/resource documents may legitimately lack item rows; automatic COMPLETED must not be interpreted as an item-level BoQ success.

| Local header-layout category | Estimate documents |
| --- | --- |
| both | 10 |
| row_number_only | 5 |
| separate_code_only | 20 |
| unknown | 7 |

Nonexclusive header counts: 30/42 documents have a separate position-code-column candidate somewhere; 15/42 have a row-number-without-code candidate somewhere. Multi-table files can have both. This is heading recognition, not human layout gold; unknown does not mean the column is absent. The field-definition decision must distinguish printed position code from row order, preserve source evidence and explicitly represent absence.

There are also 736 BoQ-labelled rows in 55 contracts and 75 rows in 4 distractors. Only 1 contract row and 0 distractor rows have all 3 numeric values. Contract annexes can contain genuine quantity tables, so these are **unverified table candidates**, not 736 proven false positives. Add table eligibility/schema checks before presenting arbitrary contract/requisites/schedule tables as usable BoQ. Example high-candidate contract ids: R0012, R0080, R0069.

## Failure taxonomy and prioritized fixes

| Existing-record classification | Document count | Example ids |
| --- | --- | --- |
| DataError | 16 | R002cfd7e10cb07e4, R1293d3ed9afed72a, R1e3249b674c158be |
| scanned_table_unsupported | 6 | R4b112f7ae6719ea9, R5ad6c69fc262d79e, R5c7892db8221cd29 |
| table_page_cap | 3 | R0005, R5ad6c69fc262d79e, Raf16efff9ba6f38d |
| processing_page_cap | 1 | Raf16efff9ba6f38d |

These cause counts overlap: 8 partial documents include 6 unsupported scanned table cases and 3 table-page caps, with 1 overlap; 1 also exceeded the processing-page cap. Persisted failed stages: tables 8, inspect 1. All 16 failed attempts record DataError and retain no stage rows after rollback; no OCR-timeout/unavailable or table-time-budget classification was found. Do not assign the separately demonstrated numeric-overflow cause to all 16 without evidence.

1. **P 1: preserve partial results when a normalized BoQ number cannot be stored.** Existing DataError failures on R002cfd7e10cb07e4 and R7100f1e572577b25 were examined once with bounded local table-only diagnostics (0.337 s/0.636 s; no pipeline/OCR/model/DB writes). The former produces 3`quantity` values outside actual NUMERIC(20,6); the latter produces 19`line_total` values outside NUMERIC(20,4). This proves incompatible parser outputs; exact DB exception subtype/layout cause is not recorded. Validate finite Decimal range before `BoqLine` binding in `backend/src/qurylys/jobs/service.py` (insertion around 211–235). Preserve raw cells, `*_raw`, evidence and other rows; mark unavailable normalized values with explicit range flags and a partial stage. Never clamp, truncate or silently round source digits. Preserve safe stage/failure classifications even if persistence rolls back. Add synthetic boundary and transaction regressions.
2. **P 1: reject malformed grouping and merged numeric cells.** `backend/src/qurylys/document_processing/tables/numbers.py` strips all whitespace before validation. A synthetic counterexample `10 20` becomes 1020. Validate grouping and detect multi-value cells before removing separators; retain valid RU/KK grouping and exact digits. Do not change frozen research normalization/raw outputs while repairing the product parser.
3. **P 2: distinguish supported item-level estimates, summaries and unrelated tables.** Gate BoQ candidates by column schema and row semantics; do not force totals/resource/schedule/requisites rows into quantity/unit-price/line-total fields. Keep the source column mapping and unknown/missing states. Add invented fixtures reflecting multiline headers, code-vs-row-number columns, multi-table pages and repeated headers; regress numeric completeness and false candidates separately.
4. **P 2: expand bounded contract role/legal-form/currency patterns.** `extraction/rules/contract.py` accepts abbreviated quoted organization forms, but these files contain public institutions and expanded forms. Contractor roles omit common supplier terminology. Currency is derived only after the first accepted amount, with a bounded parenthetical window and inflection limits. Add source-bounded preamble/requisites support, supplier-role disambiguation, currency inflections and stronger amount-clause selection; preserve exact source evidence and conservative ambiguity. Annex references must remain explicit missing/unresolved unless the relevant deadline is actually located; never borrow payment/guarantee dates. Separate primary contracts and supplements.
5. **P 2: support scanned tables and expose coverage limits.** Text OCR does not reconstruct BoQ tables: 6 partial files explicitly record unsupported scanned tables. A deterministic table OCR adapter remains a real gap; do not substitute an LLM metric. R0005 has 202 pages against `MAX_TABLE_PAGES=200` in `document_processing/tables/extract.py`; Raf16efff9ba6f38d has 1270 pages and also hits processing-page limits. Caps are deliberate safety behavior. Surface structured limit/processed/skipped counts in stage API/UI and consider explicit bounded page-range continuation. Do not remove caps or mark truncated output complete.
6. **P 2: index/observability follow-up.** Snapshot index statuses: 84 indexed, 16 not_indexed, 1 failed (Raf16efff9ba6f38d, also page-capped). Diagnose/offer bounded recovery without sending incomplete text as if it covered the whole original. Per-page OCR completion and exact safe persistence-failure categories need API visibility.

No backend application fixes were made by Codex in this iteration: the active Claude handoff assigns backend ownership to Claude. These are concrete proposals for that lane. Original documents, raw/model/frozen research artifacts and existing historical evidence remain unchanged.

## Validation snapshot

One POST validation: HTTP 201, status `completed`, rules `validation-2`, request elapsed 31.318 s. Run `01a1b13b-5da6-741e-b322-445a237380bb`; findings fully paginated, 16865 observed, 0 collection errors.

| Rule | Finding count |
| --- | --- |
| boq.duplicate_code.v1 | 532 |
| boq.line_arithmetic.v1 | 342 |
| boq.missing_value.v1 | 7876 |
| boq.no_lines.v1 | 35 |
| boq.nonpositive.v1 | 195 |
| boq.number_ambiguous.v1 | 224 |
| boq.sum_skipped.v1 | 5 |
| boq.total_missing.v1 | 6 |
| boq.unknown_unit.v1 | 4828 |
| boq.unparseable_number.v1 | 2819 |
| compare.contract_boq_total.v1 | 1 |
| compare.selection.v1 | 2 |

The project deliberately combines unrelated public works; its 2 project-level selection findings and the single contract/BoQ comparison are **not evidence of a real financial discrepancy**. Duplicate/missing/unknown/arithmetic findings concern extracted representations, many of which are incomplete or wrong candidates. They are neither human-validated source defects nor legal/engineering verdicts. A completed validation run is not a quality pass.

## Verification and remaining acceptance

- `backend/.venv/bin/pytest backend/tests/unit/test_real_docs_eval.py -q`: 11 passed, 2 subtests; privacy, fixed-loopback GET-only behavior, ownership, pagination pin/cycle, missing/error/partial state accounting, field emptiness, numeric-zero handling and code-count privacy. `ruff check` and `ruff format --check` pass on the script/tests; no application source/type/build changes required.
- Real API: 101 accepted uploads, 101 terminal jobs, one completed validation, final GET-only collection 101 documents/0 API errors. `/health/ready` reports ok for the existing ordinary stack. No new servers were started.
- Existing frontend 3100: 14 HTTP checks passed. Scoped component/jsdom checks 75+30=105 passed across 6 test files, including enum/date/review lifecycle/upload/project behavior. These use fixtures and do not prove browser layout.
- `QURYLYS_E2E_EXISTING_SERVER=true QURYLYS_E2E_PORT=3100 npm run e2e -- e2e/responsive.spec.ts e2e/qa-recheck.spec.ts --reporter=list --output=../var/real_docs/ui-tests`: both tests failed at Chrome launch, 0 ms application execution; SIGABRT/EPERM in sandbox. No page was opened. True browser geometry, keyboard, PDF pixels and final mobile acceptance remain unverified here. No retry loop, privilege bypass, model test or additional dev/preview server was used.
- These are focused checks; the full frontend/backend suites were not rerun for a script/docs change.

Local evidence: `MANIFEST.jsonl`, `MANIFEST.collected.jsonl`, `CLASSIFICATION_AUDIT.json`, `LAYOUT_FACTS.json`, `API_STATE.json`, `API_METRICS.json`, `VALIDATION_RECEIPT.json`, `JOB_FAILURE_CLASSIFICATION.json`, per-id numeric/stage diagnostics, request/source-policy/discovery evidence, upload logs, `collector-tests-final.log`, `http-smoke.log`, `ui-jsdom.log`, `ui-upload-project-jsdom.log`, `ui-tests.log`. All are under `var/real_docs/`.

Reproduce metrics without changing processing results: `backend/.venv/bin/python backend/scripts/real_docs_eval.py`. It requires the local manifest/state and running API 8001; it makes no uploads, validation, model calls or writes to the application. Dated read-only copies of metrics, manifest and failure classifications (`*.20261106T142110Z.json*`) preserve this snapshot before later reprocessing/comparison. Public-source layout/format/language gaps, the backend proposals, real browser acceptance, reuse permissions, independent annotators, freeze/preregistration and final research remain open. No GOAL_DONE or production/accuracy claim.


## UI follow-up — 2026-11-06

The largest persisted BoQ snapshot has2490rows (Reba2ef9e86a3fbc3). Analyzer previously mounted every card at once. The frontend now displays at most100cards per page with RU/KK range, previous/next/direct navigation and accessible results focus. Every extracted row remains available, including totals; this bounds DOM work, not the response size or extraction quality. A GET-only snapshot through a new-build localBFF plus2RU/KKcomponent tests traversed all2490rows across25pages, final90cards, with source callbacks retained. Fullfrontend918passed/2skipped, lint/types/isolatedbuild passed. Newbuild .next-boq-pagination was HTTP-tested on owned3120then stopped; ordinary3100was not promoted. Truebrowseracceptance remains blocked as above. Details `.orchestrator/codex_reports/20261106T143547Z.md`; existing dated corpus/metrics baseline unchanged.


## Validation UI follow-up — 2026-11-06

The16865-finding snapshot exposed a second UI cost: validation previously loaded338APIpages before mounting allcards. The frontend now requests50findings initially and follows run-pinned cursors only on explicit navigation, rendering one page at a time. Global counters remain global; category counters are explicitly page-local. Deep links use direct finding lookup with project/latest-run checks. Two GET-only RU/KK mounted-DOM tests against the realBFF verified the first50, next50distinctids, cached return and focus; these are not browser pixel/keyboard proofs. Fullfrontend930passed/2skipped, lint/types/isolatedbuild passed;14HTTPchecks each on newpreview and ordinary3100. Ownedpreview stopped. NativeChrome access was denied, so visual acceptance remains open. The analyzer still loads the full snapshot for cross-document field reasons; an affected_field_id API filter is proposed to Claude. No public-document baseline was overwritten or reprocessed.

## Reprocess after backend fixes — 2026-11-07 (reprocess4, rule-only, no models)

Same 101 public PDFs, new attempts (baseline above preserved). Job ids: `var/real_docs/API_STATE.reprocess4.json` (local).
Fix commits: 067e354 (contract rules), c62a5e2, f4ad0f1, 2085d1c, 9dd3128 (BoQ), 3de6f4c, 7d4e3e8, 77cb4ff, 16bed54 (validation).

| Metric | Baseline (2026-11-06) | reprocess4 |
|---|---|---|
| Jobs FAILED | 16 | 0 |
| Estimates COMPLETED / PARTIAL / FAILED (42) | 18 / 8 / 16 | 28 / 14 / 0 |
| Contracts: customer / contractor found (55) | 0 / 1 | 55 / 54 |
| Contracts: number / currency / deadline found | 37 / 5 / 1 | 53 / 55 / 25 |
| Contracts: total_amount found | 55 (17 correct on spot-check) | 39 (all spot-checked correct) |
| Contracts: contract_date found | 55 (≈48 were a 2003 law date) | 1 (54 explicit not_found reasons) |
| BoQ lines persisted for contracts | 403 junk annex rows | 0 (stage note) |
| Estimate item rows with qty+price+total | 363 | 11115 |
| … of which qty×price≈total (1%) | — | 10336 (93.0%) |
| Estimate docs with zero lines | 32 | 7 (6 are tender specs/drawings, 1 resource-only) |
| Validation findings / errors | 16865 / — (41477 / 8304 after line growth, before validation fixes) | 7229 / 88 (reprocess4); 6123 / 88 after 4f50e32 (reprocess5) |
| Validation run time | 31 s (16865) → >30 min (auto-resolve row by row) | 8.4 s |

Presence and spot-check precision are NOT accuracy: no independent gold labels exist for this corpus.
Remaining known gaps: 77 line totals printed in thousands without header evidence (still errors), borderless
column-boundary overflow into the unit cell (~1100 rows), signature-block rows captured as items (~32), scanned table
pages (OCR geometry unsupported), 200-page table cap.


## UI follow-up — 2026-11-06T20:20:36Z

A GET-only UI integration check used the current project snapshot: 6123 findings and
784 rows for document Reba2ef9e86a3fbc3. Four RU/KK source-component/jsdom checks passed:
bounded BoQ rendering, grouped page/schema metadata, summary-row presentation, finding
pagination and direct finding resolution. This does not rerun or replace the extraction
comparison above. Numeric counter presentation now uses NBSP grouping in both languages;
BoQ cost units and parser flags and precision-aware finding details are localized without
rescaling source values. Synthetic tests cover exact large decimal strings and unit labels.

Remaining UI gap: category/severity/status filtering is absent from the validation UI/client.
A complete filtered snapshot contract is needed; filtering just the loaded page would hide
matching findings. Native browser layout and PDF-pixel acceptance remain unverified because
of the existing sandbox browser denial. See `.orchestrator/codex_reports/20261106T202036Z.md`.


### UI follow-up — 2026-11-06T20:28:01Z

Validation category/severity/status filters now query the whole pinned run through the existing
server filters, with50cards per page and separate global counts. Filter combinations do not
show an invented total: the API returns full-run counts, not intersection counts. GET-only RU/KK
DOM tests passed against the6123-finding snapshot, including filtered cursor navigation/reset.
No new extraction, validation run, accuracy measurement or source-data change occurred.

Current DTO gap verified on contract R0001:7fields,1missing, no reason property;4successful
stages carry no public note. Expose allowlisted persisted not_found_reason and stage note_code
for boq_lines_skipped_for_doc_type before the requested explanations can be rendered truthfully.
Details and verification: `.orchestrator/codex_reports/20261106T202801Z.md`.

### UI navigation follow-up — 2026-11-06T20:31:26Z

A validation deep-link navigation defect kept obsolete reads alive after the view changed,
including an unnecessary subsequent detail request. Cancellation now reaches both requests;
two synthetic lifecycle counterexamples failed before the fix. Six read-only RU/KK DOM checks
against the existing 6123-finding run and 784-row estimate snapshot passed on the isolated new
build. No corpus reprocessing or validation was run. This is UI/runtime evidence, not extraction
accuracy or browser pixel/layout acceptance. See the corresponding Codex iteration report.


### UI follow-up — 2026-11-06T20:35:20Z

The real-project finding review dialog still contained two controls without an id or name
(F-20). Both now have stable names and retain localized associated labels. GET-only checks
opened an actual finding in RU/KK and verified the controls (2 passed); existing decision
lifecycle tests passed (23). This is component/transport evidence, not a new extraction,
validation or accuracy measurement; native browser acceptance remains unverified.


### UI follow-up: stale source links (2026-11-06T20:39:11Z)

Current-extraction source links that reference an absent field or BoQ row now show an explicit
RU/KK notice instead of silently displaying the current list without explaining the missing
selection. Only successful current reads establish absence; loading/network errors retain
retry semantics. GET-only local checks use the current Reba2ef9e86a3fbc3 snapshot with synthetic
absent IDs and a valid final-row ID (2 locales), without reprocessing or changing corpus data.
This is navigation behavior evidence, not field accuracy or historical-result reconstruction.


### UI follow-up: PDF focus (2026-11-06T20:44:08Z)

PDF repainting for zoom, viewport resize or manual return to an evidence page previously
repeated the highlight's focus/scroll action. It now transfers focus once per deliberate
source selection, retaining keyboard-control focus during ordinary navigation. Eight new
synthetic regressions cover these transitions, delayed paint and repeated selection.
Two GET-only RU/KK checks mount the analyzer with current Reba2ef9e86a3fbc3 data and simulated
PDF.js paint to verify source wiring and scaled-overlay focus behavior. No corpus data was
changed. This is component integration evidence, not native browser/pixel or accuracy evidence.

### UI follow-up — 2026-11-06T20:52:15Z

PDF source links outside the loaded original's page bounds now show a localized RU/KK
warning while allowing manual navigation and recovery to valid evidence. This was a
synthetic invalid-link counterexample; no bad citation or extraction-accuracy rate is
claimed for the corpus. GET-only actual DTO checks passed in both locales with simulated
PDF bounds/paint; native browser rendering remains unverified. Evidence:
`.orchestrator/codex_reports/20261106T205215Z.md`. No reprocessing or validation was run.


### UI follow-up: uncertain review responses (2026-11-06T20:56:21Z)

An injected lost-response diagnostic using document R0001's actual field DTO confirmed
that the UI now rereads fields after an uncertain decision outcome. RU/KK component
checks use GET only against the real API; the decision response is simulated and no
review is written. Correction unit cases separately verify findings-cache refresh,
draft retention and sequence protection. This is a system resilience check, not an
observed corpus extraction failure or an accuracy measurement. Evidence:
`.orchestrator/codex_reports/20261106T205621Z.md`.

### UI follow-up: known review history (2026-11-06T21:01:58Z)

Field-review history now retains embedded snapshot decisions while paginated reads
return concurrently appended newer decisions. Two synthetic RU/KK counterexamples
failed before the fix and pass after it; existing GET-only public-corpus UI checks
also pass. This is a synthetic resilience diagnostic, not an observed corpus failure
or accuracy result. No review or other corpus data was written. Native browser
acceptance remains unverified. Evidence: `.orchestrator/codex_reports/20261106T210158Z.md`.


### UI follow-up: package review drafts (2026-11-06T21:08:40Z)

Synthetic concurrency tests found package drafts were discarded when a row decision
sequence changed. Drafts now persist and stale displayed context blocks submission,
including requirement counts changed through document reclassification. Refusals retain
drafts; successful receipts clear only the saved row. This was not a public-corpus
failure or extraction measurement. Existing GET-only corpus UI regressions pass; no
package/corpus writes were made. A server dependency-revision fence remains proposed
because target-row sequences alone do not version recomputed requirement facts.
Evidence: `.orchestrator/codex_reports/20261106T210840Z.md`.


### UI follow-up — 2026-11-06T21:11:36Z

Synthetic package-decision fault injection (not a corpus accuracy observation)
showed that a lost save response followed by failed readback deleted drafts by
unmounting the report. The UI now retains the report/forms, blocks sending until
successful readback, and preserves the version fence when the server did commit.
Four RU/KK committed/uncommitted cases pass; full frontend1053 passed/2 skipped.
Twelve GET-only real-corpus regression checks also passed against the new build;
no corpus reprocessing, validation or review writes. Native visual acceptance
remains unverified. Details: `.orchestrator/codex_reports/20261106T211136Z.md`.


### UI follow-up — 2026-11-06T21:15:40Z

Experimental OCR table source/low-confidence flags now have RU/KK explanations;
no engine score is presented as extraction accuracy. Four synthetic component
cases cover optional warnings. Existing real-corpus GET-only UI regression:
12 checks passed against each ordinary/new build (6123 current findings,784 sampled
BoQ rows); no reprocessing or validation run. OCR flag behavior itself remains
synthetic evidence because experimental OCR is off. Native mobile/keyboard/PDF
pixel acceptance remains unverified after the recorded browser environment denial.


### UI follow-up — 2026-11-06T21:18:18Z

Resetting validation filters removed the focused reset button and lost keyboard
position. Fixed by returning focus to the category filter; RU/KK regressions failed
before the fix and now pass. GET-only mounted UI checks against the current local
6123-finding snapshot also pass. This is UI behavior evidence, not extraction accuracy
or native-browser/mobile acceptance. See .orchestrator/codex_reports/20261106T211818Z.md.

### UI follow-up — 2026-11-07T08:53:04Z

Failed final history-page retry now preserves keyboard position, with RU/KK
fault-injection regressions. Ordinary3100 retained12 GET-only corpus UI checks
and14 HTTP checks. The retry failure itself is synthetic evidence; no extraction
accuracy or native-browser/mobile acceptance claim. See
.orchestrator/codex_reports/20261107T085304Z.md.

### UI follow-up — 2026-11-07T09:00:26Z

Validation row labels now agree with analyzer's one-based row labels; stored API
indices remain zero-based. Two RU/KK checks against actual linked finding/BoQ IDs
confirm identity, within16 GET-only corpus UI checks each on ordinary and new
builds. This is display consistency evidence, not extraction accuracy or native
browser/mobile acceptance. See .orchestrator/codex_reports/20261107T090026Z.md.


### UI follow-up — finding decision drafts (2026-11-07T09:11:24Z)

Finding drafts no longer silently adopt newer query versions. RU/KK warning and
explicit new-decision action prevent old comments from being sent for a changed
state; comments survive unchanged GET refreshes. Two added GET-only real-finding
checks passed within20corpus DOM checks on each ordinary/new runtime. Concurrent
updates are synthetic component tests; no live findings were modified. This is UI
regression evidence, not extraction accuracy or native-browser acceptance.

### UI follow-up — 2026-11-07T09:16:25Z

Finding review preserves the displayed snapshot, comment and keyboard position
after a failed detail refresh; RU/KK notice blocks decisions until a successful
GET. GET-only checks against actual finding DTOs passed in both locales, with
failed delivery explicitly injected. No corpus decisions, processing or validation
were repeated. This is UI resilience evidence (jsdom), not extraction accuracy
or native browser acceptance. See `.orchestrator/codex_reports/20261107T091625Z.md`.

### UI follow-up — 2026-11-07T09:25:30Z

Session correction forms now preserve cached values and keyboard focus after a
failed field refresh, with RU/KK notice and correction submission blocked until
successful GET. Both locales passed with actual contract field DTOs, a synthetic
unsent session checkpoint and an injected read failure. The project scan was
restricted to one actual document for this diagnostic. No corpus writes or
model calls; jsdom evidence, not accuracy or native-browser acceptance.
See `.orchestrator/codex_reports/20261107T092530Z.md`.

### UI follow-up — 2026-11-07T09:46:34Z

Cached later/filtered validation pages now retain cards and unsaved decision drafts
after failed background reads. RU/KK checks load an actual later page through the
BFF and inject a failed GET, preserving card/focus through retry.30GET-onlycorpus
DOM checks passed each ordinary/new runtime. No corpus mutations; this is UI
resilience evidence, not extraction accuracy or native mobile/browser acceptance.
See `.orchestrator/codex_reports/20261107T094634Z.md`.

### UI resilience follow-up — 2026-11-07T09:51:01Z

GET-only local-corpus UI checks exposed another draft-loss path: a temporary
failure reading document metadata unmounted the analyzer, including cached BoQ
pagination and open correction inputs. Network/5xx failures now retain that
state with RU/KK notice/retry; definitive401/403/404 still block access.32corpus
DOM checks and14HTTP checks passed on each ordinary3100 and isolated3120 build.
Fault injection was synthetic; source components used actual local DTOs. This is
UI resilience evidence, not extraction accuracy or native/mobile/PDF-pixel proof.
See `.orchestrator/codex_reports/20261107T095101Z.md` for commands and limits.


### UI follow-up — 2026-11-07T10:01:51Z

Validation cached snapshots now hide findings, run metadata, totals and filter
facets after definitive project/page401/403/404; successful GET restores the
same cursor. Linked-finding401/403 hide cached content;404 remains missing-finding
semantics. Transient errors still preserve drafts/filter/focus. Local GET-only
RU/KK checks with actual corpus DTOs and injected failures passed (36component
checks and14HTTP checks each ordinary/isolated build). No corpus reprocessing,
new validation, live review, model call or accuracy measurement. Native/mobile/
PDF-pixel acceptance remains unverified. Report:20261107T100151Z.md.

### UI follow-up — 2026-11-07T10:12:31Z

Mounted analyzer and validation snapshots now remain hidden when a definitive
read refusal is followed by a failed server retry; only a successful read of the
same query restores visibility.36GET-only local corpus DOM checks passed per
ordinary and isolated build endpoint, including injected refusal→503→success
sequences. Faults are synthetic and PDF painting simulated; no new extraction,
validation, accuracy measurements or native browser acceptance are claimed.
Details: `.orchestrator/codex_reports/20261107T101231Z.md`.

## 2026-11-07T10:24:08Z — localized unknown schema
- Unknown BoQ table schema now uses a safe RU/KK label; 6 pre-fix counterexamples,
  43 focused /1199 full tests passed+2skipped;lint/types/isolatedbuild passed.
-40GET-onlycorpusDOM+14HTTP each3100/new3120 passed; new metadata synthetic.
  Initial fixture removed unrelated flags; corrected to preserve them. Native/
  compiled-client/mobile/PDFpixels remain unverified after prior browser denial.
- No reprocess/validation/backend/models/corpus changes. Fieldreason DTO absent;
  existing safe-reason/stagenote/packagefingerprint handoffs remain pending.
  Owned3120closed;3100retained;build.next-schema-fallback awaits promotion.
  Report20261107T102408Z.md; fullqueue/humangates/21originals remain;noGOAL_DONE.


### Page-only source navigation follow-up (2026-11-11T12:49:18Z)

A page-only citation could navigate the PDF without moving keyboard focus or
scrolling the page into view. The viewer now focuses the labelled painted page
once per source selection, preserving manual navigation and zoom focus; no bbox
is fabricated. The GET-only corpus UI harness passes40 checks in RU/KK including
this wiring. PDF painting/scrolling are simulated; native/mobile/pixel acceptance
is still open. An initial run was blocked by unavailable database (503); it is
retained as failed evidence and is distinct from the later successful run after
independent infrastructure restoration. No document reprocessing, validation or
accuracy measurement was performed. Details: `.orchestrator/codex_reports/20261111T124918Z.md`.

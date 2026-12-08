# Submitted thesis protocol (Assignment 7/9) vs implementation

Date: 2026-12-06, statuses updated 2026-12-07. Sources: the Path A readiness audit (A7 methodology / A9 results plan), the assignments consistency audit (A1, A6-A12), `docs/RESEARCH_DEVIATIONS_FROM_A6.md`, `docs/DECISIONS.md` and the autonomous run plan. No experiment has been run and no results exist.

## Scope

- Compares the wording of the submitted protocol (A7 Methodology, A9 Results plan; A6 where A7 repeats it) with what the research code and docs currently do. File:line references come from the readiness audit; paths are relative to `backend/src/qurylys/` unless stated.
- Covers Path A only (verified text -> LLM -> scoring). Path B is a separate protocol and is not touched.
- Extends `docs/RESEARCH_DEVIATIONS_FROM_A6.md` (written 2026-11-06 against A6) with the A7/A9 wording and the audit findings of 2026-12-06.
- Quotes are taken from the assignment texts as quoted in the audits. Where the audits give only a paraphrase, the cell says "paraphrase".

## Decision summary

The plan decisions below are labelled PLAN-D1 to PLAN-D4 to avoid confusion with the project decision ids D1-D34 in `docs/DECISIONS.md`.

- **PLAN-D1.** The thesis equals the submitted A7 protocol. A versioned protocol profile `thesis_v1` is added: 6 contract fields (no `currency`), one BoQ item row, 6 conditions, 3 runs, 540 calls, unadjusted CIs, B = 2000 paired document-level bootstrap, 5 error codes plus a service-failure label. Product extras (`currency` field, 5-10 BoQ lines, Holm correction, local-model E2, 7-category error taxonomy) stay in the product as `product_default` or exploratory/amendment. They are off in `thesis_v1`, are reported separately and never appear in primary thesis results.
- **PLAN-D2.** No hosted LLM calls in the current autonomous run. End-to-end verification uses a mock/offline provider only.
- **PLAN-D3.** Kazakh/mixed versions and reference answers are human work. Tooling produces drafts with status `needs_review` and blank reviewer packets; nothing is marked verified automatically.
- **PLAN-D4.** Real excerpt text, glossary and reviewer packets live under `var/` (gitignored). Git receives code, synthetic fixtures, schemas and hash-only manifests.

## Table

Status words: "done (thesis_v1)" = implemented under PLAN-D1 and covered by tests (unit + `tests/integration/test_thesis_v1_e2e.py`). "TODO" = identified in the audit, no decision or work recorded yet. "Open" = needs owner/supervisor confirmation (see the last section).

| Item | Submitted protocol (A7/A9 wording) | Current code (file:line from audit) | Decision |
|---|---|---|---|
| Contract fields | A7 sec 2 / A9 Table 2: contract number, date, customer, contractor, total amount, completion deadline (6 fields). | 7 fields incl. `currency` (`evaluation/models.py:17-25`; `docs/RESEARCH_DESIGN.md:44`, D32). | done (thesis_v1): 6 fields; a `currency` gold unit is refused under thesis_v1. `currency` stays `product_default`, reported separately. |
| BoQ excerpt unit | A7 sec 2: "Each bill-of-quantities excerpt will contain one clearly identified item row with its code, description, unit, quantity, unit price and line total." | 5-10 lines per excerpt, averaged within excerpt (`docs/RESEARCH_DESIGN.md:57`, D20; `evaluation/aggregate.py:30`). Prompt makes the model extract every printed row (`research/prompts/v1.py:41-45`); spurious rows and order-based pass-2 matching can score the wrong row (`evaluation/boq_matching.py`). | done (thesis_v1): exactly one BoQ gold line per excerpt is enforced (`protocol.gold_structure_issues`). 5-10 lines stay `product_default`/exploratory. Matching (`evaluation/boq_matching.py`): item-code match first; when the code does not match, pass 2 pairs the gold row with the first remaining predicted row by order, which can be a different printed row if the model outputs extra rows. Leftover predicted rows are counted as spurious. Draft excerpts are built as column header + section heading + one item row, so the text holds no other item row; a model that emits the heading as a row and also gets the item code wrong is handled by matching 1.1.0: pass 2 skips predicted lines without quantity, unit, price or total (RESEARCH_DESIGN §9). |
| Scored-position counts | A7: "180 base field positions", "3,240 planned field predictions"; A9 Table 3 denominator 810, Table 5 270. | These denominators hold only with 6 contract fields and 1 BoQ row; project design gives contract 15x7 = 105 and BoQ 15x6x(5-10 lines). | Follows from the two rows above; true again under `thesis_v1`. |
| Primary inference | A7 sec 4: "...unadjusted intervals, without separate significance claims." A9 Result 1: "The six comparisons will be reported together with unadjusted intervals and no separate significance claims." | Holm over the 6 primary tests (`evaluation/aggregate.py:463-476`); decision labels `supported`/`contradicted`/`not_supported` (`docs/ANALYSIS_PLAN.md:79`); Holm is an addition to A6 (deviations row 5). | done (thesis_v1): the decision is read from the unadjusted 95% CI (`unadjusted_ci_decision`) for the `ALL` analysis only; Holm is exported as `p_holm_exploratory`. Sensitivity rows carry no decision. Product Holm labels stay in `product_default`. |
| Bootstrap | 2,000 paired document-level resamples, 95% percentile CI (A6, A7, A9). | `B_DEFAULT = 2000` (`evaluation/bootstrap.py:12`); one index set per replicate (`bootstrap.py:31-44`); percentile CI (`bootstrap.py:47-53`). | Conforms; no change. The unit is the excerpt, so "document-level" holds only if one excerpt per document is enforced (next row). |
| One excerpt per document | A7/A9: 30 excerpts from 30 documents (document-level bootstrap). Audit lists the check as missing; exact A7 sentence not quoted in the audit. | Only `source_doc_ref` uniqueness (`research/dataset.py:227-229`); no uniqueness of `source_doc_group` or `source_file_sha256` within the final set; overlap check is pilot-vs-final only (`dataset.py:419-449`). | done: `invariants.source_document_issues` refuses two excerpts from one source document. |
| Conditions and invariants | A7: facts, numbers, dates, parties and structure identical across conditions (paraphrase). | Invariant 1 is machine-checked (`research/gold.py:214-227`, `dataset.py:534-537`). Invariants 2-4 are a human-set `invariants_passed` flag (`dataset.py:508-512`); `substitution_log` is never read. | done: numeric-token identity across the six versions and substitution spans checked against `substitution_log` and the glossary (`research/invariants.py`); a missing log is an error under thesis_v1. |
| Variants from glossary | A7 sec 3: "Variants will come from documented usage, with examples and sources recorded in the glossary." | Glossary schema has `attestation`, `valid_a`, `valid_b` (`dataset.py:157-173, 298-306`) but is not validated. CLI `freeze` never sets `glossary_id` (`research/cli.py:186-202`, `freeze.py:203-205`), so `glossary_sha256 = null` and later glossary edits go undetected. | done: freeze binds `glossary_id` and `glossary_full_sha256`; accepted terms need attestation and `valid_a && valid_b` (`invariants.glossary_term_issues`). Glossary content and approval remain human work (PLAN-D3). |
| Normalisation equivalents | Only glossary-approved equivalents map together (A6/A7, paraphrase). | Hard-coded tables (`evaluation/normalize.py:75-85` units, `88-100` legal forms, `67-72` currency aliases), not derived from the glossary. Not mapped: `комплект`, `штука`, `м.п.`, `100 м2`. | TODO (audit 6a-6): glossary <-> normaliser consistency check; extend the lexicon with logged formatting equivalents. |
| Error codes | A6/A7/A9: missing, wrong value, wrong field, unsupported value, invalid JSON, plus service failure as a separate label. | Seven categories: `none`, `missing`, `incorrect`, `wrong_field`, `hallucinated`, `invalid_json`, `infra_failure` (`evaluation/scoring.py:50-69, 186-210`). | done (thesis_v1): `error_categories_labelled.csv` adds the submitted names (next section); stored codes are unchanged. |
| Models | A7 sec 3: "One hosted model version will be selected"; A9/A12 "one model". | E1 hosted (not yet chosen) plus E2 local `qwen3:4b-instruct-2507-q4_K_M`, 2 x 540 calls (D7, D31). | thesis_v1: one hosted model only. E2 stays exploratory and is never pooled with E1. Hosted model choice is a human gate (Open). |
| Output mode | Project protocol (RESEARCH_DESIGN sec 12, not an A7 quote): output mode frozen, recorded per call, never switched per call. | `output_mode` is not an accepted param (`research/invocation.py:20`); adapter falls back `json_schema` -> `json_object` per call (`inference/openai_compat.py:161-165`); `response_mode` is returned (`openai_compat.py:207-210`) but not persisted (`research/ledger.py:25-44`, `research/runner.py:418-440`). | done: per attempt `llm_call_ledger.config["output_mode"]` and `config["provider_response"]` (request id, served model). Under thesis_v1 a schema fallback aborts the run. Not yet in `calls.csv` (ledger only). |
| Response consistency | Paraphrase: share of fields where all 3 runs give the same normalised answer (planned in `docs/ANALYSIS_PLAN.md:88`). | No code computes or exports it. | done: `response_consistency.csv` (complete positions only; incomplete positions reported separately; `n_consistent_all_none` counts consistently empty answers); A9 Table 5. |
| Run logs | A7: record model id, settings, timestamps, prompts, raw responses, failures (paraphrase). | `model_call` and `llm_call_ledger` store most of it (`db/research_models.py:403-422, 468-484`); actual output mode and provider request id are not stored; `calls.csv` has hashes only. | done (same item as Output mode). |
| Agreement | A7: "exact agreement percentage by field", disagreements "discussed and resolved". | Percent + kappa, thresholds 0.90/0.80 at freeze (`dataset.py:378-416, 563-579`); computed on latest non-superseded labels, not a pre-adjudication snapshot; adjudication by a third person (`gold.py:94-140`). | TODO (audit 6a-8): persist an agreement snapshot before the first adjudicator label. Stricter adjudication rule: Open. |
| Reuse rights | A7 sec 2: "30 publicly accessible documents with permitted research reuse"; sec 6: public availability alone is not permission to redistribute. | Pool manifest: `reuse_terms_text` = "not stated" for 101/101 records. | BLOCKED-HUMAN: record reuse basis per document; otherwise exclude (`docs/RESEARCH_DESIGN.md` sec 17). |
| Sensitivity analyses | A7: exclude service failures; remove the description field (BoQ only). | `EXCL_INFRA`, `ALL_BOQ5`, `EXCL_INFRA_BOQ5` (`evaluation/aggregate.py:54-57, 235-236, 453-461`). | Conforms. Under thesis_v1 all of them are labelled `sensitivity` with no decision. |
| Dry-run budget estimate | ~$20 total. | Estimate uses `chars / 3` (`research/cli.py:240`); repo calibration is ~1.26-1.75 chars/token (`inference/budget.py:30-44`), so input tokens are underestimated ~2x. | done: `inference/token_estimate.py` (script-aware). |

## Error-code name mapping

Thesis tables use the submitted names via `error_categories_labelled.csv`; code and the base exports keep the code names.

| Submitted name | Code name |
|---|---|
| missing | `missing` |
| wrong value | `incorrect` |
| wrong field | `wrong_field` |
| unsupported value | `hallucinated` (grounding heuristic: value not found by the frozen scanner in that condition's text) |
| invalid JSON | `invalid_json` |
| service failure | `infra_failure` |
| (correct; bookkeeping only) | `none` |

## Open items needing owner/supervisor confirmation

1. Confirm PLAN-D1: `thesis_v1` as the thesis protocol, with 6 contract fields and one BoQ row, versus amending A7/A9 to the 7-field / 5-10-line design (assignments consistency audit M3: do not leave both).
2. Confirm that Holm-Bonferroni and decision labels are reported separately and not as thesis primary inference (A7/A9 promise unadjusted intervals; deviations row 5, D13).
3. Confirm that E2 (local model) is declared as an extension beyond the proposal, since A7-A12 say one model.
4. Pending owner decisions listed in the audit: D11 (T = 0), D13 (Holm), D14 (MIXED rule), D26 (pre-registration), D29 (strict string schema), D34 (coverage caps).
5. Reviewer names (A, B, adjudicator), D6/D17.
6. Reuse basis for each source document (all 101 pool records say "not stated"), or permission to draw the 30 excerpts from outside this pool.
7. Whether the third-person adjudication and the kappa thresholds (stricter than A7's "discussed and resolved") are acceptable to the supervisor (deviations row 13).
8. Assignment-side wording issues from the consistency audit (A10 "created manually" variants, A8 concept matrix, A9 "no model has been tested") are tracked in the audit, not here; A11/A12 fixes are recorded in the run plan as already applied.

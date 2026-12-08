# Run readiness checklist: thesis experiment (Path A)

Date: 2026-12-06, updated 2026-12-07. Source: Path A readiness audit, assignments consistency audit and the autonomous run plan. Protocol decisions are in `docs/PROTOCOL_ALIGNMENT.md`.

## Status legend

- **DONE** — verified in the audit.
- **IN PROGRESS** — being worked on now.
- **BLOCKED-HUMAN** — cannot be done by agents; needs a person.
- **TODO** — identified, not started or not recorded as started.

## Code readiness

| Item | Status | Note |
|---|---|---|
| Pipeline: import -> validate -> freeze -> randomized 540-call run (resumable, ledgered, budget-guarded) -> deterministic scoring -> paired bootstrap (B = 2000) -> CSV exports | DONE | Verified end to end with a scripted offline mock in `tests/integration/test_thesis_v1_e2e.py` (540 calls, byte-identical re-analysis, Tables 1-5 rendered). |
| Six primary comparisons, two sensitivity analyses, invalid-JSON-as-zero, service-failure label | DONE | Under `thesis_v1` only the `ALL` analysis carries a decision; `EXCL_INFRA` and the BoQ-without-description rows are labelled `sensitivity` with no decision (`research/analysis.py:apply_primary_decision`). |
| Unit tests | DONE | `uv run pytest -q tests/unit`: 3049 passed, 1 skipped (2026-12-07, after normaliser v1.5.0 and the agreement snapshot). |
| Integration tests | DONE (re-run pending) | `QURYLYS_TEST_DB=qurylys_test_a_full uv run pytest -q -m integration tests/integration`: 417 passed (2026-12-07) before the last changes; the new `test_agreement_snapshot.py` and `test_glossary_normaliser_wiring.py` have not run yet because the local Postgres container was paused. A bare `uv run pytest` fails at collection because of duplicate test basenames among uncommitted Codex vision tests; directory-scoped runs are green. |
| `thesis_v1` protocol profile and conformance tests | DONE | `research/protocol.py`: 6 contract fields, exactly one BoQ gold line, unadjusted-CI decision, Holm only as `p_holm_exploratory`, thesis error labels. Final freeze requires a profile; a pilot with schema fallback blocks a final run. |
| `research prep` tooling | PARTIAL | `python -m qurylys.research.prep anonymize` (letter-coded pseudonyms, no new digits) and `mixed` (MIXED version from aligned RU/KK files). Inventory, selection and reviewer-packet scripts exist only under `var/goal_audit/` (gitignored). Drafts stay `needs_review`; nothing is verified automatically. |
| QA invariants | DONE | `research/invariants.py`: numeric-token identity across versions (ordered within a language, multiset across languages, thousands joining, unit powers separate), substitution spans checked against the glossary, gold grounding (canonical in RU_STANDARD, `accepted_forms` elsewhere), one excerpt per source document, glossary attestation and `valid_a`/`valid_b`. |
| Response-consistency metric | DONE | `response_consistency.csv`: share of complete field positions with the same normalised answer in all 3 runs, plus `n_consistent_all_none` (consistently empty); shown in Table 5 and its notes. |
| Actual output mode and provider identity recorded per call; schema fallback disabled for research | DONE | `llm_call_ledger.config["output_mode"]` and `config["provider_response"]` (provider request id, served model name). Under `thesis_v1` a schema fallback aborts the run (`OutputModeFallbackRefusedError`). |
| Glossary hash and validation in the CLI freeze path | DONE | Freeze manifest binds `glossary_id` and `glossary_full_sha256`; code hash covers protocol, invariants, dataset, freeze, providers and CLI modules. |
| One-excerpt-per-document uniqueness check | DONE | `invariants.source_document_issues`. |
| Invariant checker for condition invariants 2-4 | DONE | See QA invariants. |
| Normaliser v1.5.0 | DONE | v1.5.0 adds spelled-out/inflected RU and KK unit forms, Kazakh state legal forms (KGU, KGP, KGKP, RGKP, NJSC) and USD spellings; scaled units (`100 м3`) stay separate. Earlier: durations `DUR:<n>:<D/W/M/Y>:<calendar/working/unspecified>` without unit conversion, exact decimals, Kazakh inflected dates, month precision, `parse_status` (invalid dates reported, not coerced). |
| Glossary <-> normaliser consistency check | DONE | `invariants.glossary_normaliser_issues` (split / merge / empty / unparsed value terms) runs inside `validate_dataset` as `glossary_normaliser`, with the profile's glossary severity (thesis_v1 final: error). Audit 6a-6. |
| Agreement snapshot before first adjudicator label | TODO | Audit 6a-8. |
| Dry-run estimator with calibrated chars/token ratios | DONE | `inference/token_estimate.py`: script-aware (Cyrillic 1.5 chars/token), conservative. |
| Error-category rename map for thesis tables | DONE | `error_categories_labelled.csv` with thesis labels; stored codes unchanged. |
| Thesis tables | DONE | `python -m qurylys.research.thesis_report EXPORT_DIR --out OUT_DIR` renders A9 Tables 1-5 (Markdown and HTML); missing cells are shown as a dash and listed, never filled. |
| CLI support for `derived_from_id` | DONE | `"derived_from": "<pilot config uuid>"` in the freeze JSON; pilot-level checks follow the chain (`tests/integration/test_cli_derived_from.py`). |
| BoQ one-row matching guard | DONE | Matching 1.1.0: pass 2 skips predicted lines without quantity, unit, price or total (RESEARCH_DESIGN §9). |

Code edits must wait until no reprocess job is running (project memory: the pipeline child loads source from disk).

## Data readiness

| Item | Status | Note |
|---|---|---|
| Candidate pool | DONE | 101 PDFs: 55 contract, 42 BoQ, 4 other; 4,488 pages. Types and languages are local heuristic guesses, not independent review. |
| Reuse terms | BLOCKED-HUMAN | `reuse_terms_text` is "not stated" for all 101 records. Reuse basis (source, date, terms) must be confirmed and recorded per document; documents without it are excluded. |
| Select 35 documents (30 final + 5 pilot, disjoint) by the fixed rule | BLOCKED-HUMAN | Depends on the reuse basis. |
| Anonymise; human-verify text layers | BLOCKED-HUMAN | |
| Final and pilot dataset manifests | TODO | `datasets/research/MANIFEST.md` and `datasets/pilot/MANIFEST.md` are 3-line placeholders (audit 6a-14). |
| Runnable dataset | DONE (synthetic only) | The only runnable dataset is the synthetic fixture `tests/fixtures/research/synthetic_pilot_v1`. |
| Real excerpts, glossary, packets | DRAFT | Draft selection under `var/goal_audit/data2/` (gitignored), from a 171-document pool: 10 primary + 2 pilot contract composites (15 needed) and 15 primary + 3 pilot BoQ excerpts; glossary candidates with attestations; a 246-row blank reviewer worksheet. The draft manifest is `kind=pilot`, `hosted_use_permitted=false`; reuse terms are unresolved for every document, and there is no Kazakh BoQ in the pool, so KZ versions need human translation. Nothing is verified. |

## Human work

| Item | Status |
|---|---|
| Two bilingual reviewers, at least one with construction-document experience (names open, D6/D17) | BLOCKED-HUMAN |
| Third-person adjudicator (the author never adjudicates alone) | BLOCKED-HUMAN |
| Informed consent for reviewers; encrypted storage, separate re-identification key, six-month deletion | BLOCKED-HUMAN |
| Independent blind labelling with supporting spans | BLOCKED-HUMAN |
| Kazakh and mixed-language versions: human approval (bilingual original or human translation/post-edit, never the tested model) | BLOCKED-HUMAN |
| Bilingual glossary with attestation and two-annotator validity ratings: approval | BLOCKED-HUMAN |
| Owner decisions D11, D13, D14, D26, D29, D34 | BLOCKED-HUMAN |
| Supervisor receives the freeze manifest (pre-registration) before the final run | BLOCKED-HUMAN |

## Budget and model

| Item | Status | Note |
|---|---|---|
| Hosted spend opt-in by the owner | BLOCKED-HUMAN | Off by default. Needs API key, `QURYLYS_LLM_PRICES`, `QURYLYS_HOSTED_LLM_ENABLED=true`, `hosted_use_permitted` on the dataset, `hosted_opt_in` on the config, `--i-confirm-hosted` on the run. |
| Hosted model choice | BLOCKED-HUMAN | By pre-stated criteria after the pilot (JSON validity, T = 0 support, cost, data terms), not by pilot accuracy; verify provider retention/training settings. Mutable model aliases are refused at freeze. |
| Raise the $3 default cap | BLOCKED-HUMAN | `QURYLYS_HOSTED_LLM_BUDGET_USD` defaults to 3.0; raising it within the ~$20 total is an explicit human step. |
| Cost estimate | DONE | The dry-run estimate uses the script-aware token estimator (Cyrillic 1.5 chars/token), so it is conservative for RU/KZ input. It is still an estimate: the budget guard on real usage is what enforces the cap. |

No hosted LLM call is made in the current autonomous run (PLAN-D2).

## Launch sequence

All stages are database-backed and need PostgreSQL. Commands from `backend/`, after `docker compose -f ../infra/docker-compose.yml up -d` and `uv run alembic upgrade head`. This sequence is the offline mock path from the audit (section 4); it was not executed in the audit because Postgres was unavailable.

1. Import the dataset, then validate (`--freeze` adds the freeze checks).
2. Freeze the config (outputs a `config_id`).
3. Dry-run with the mock provider (writes nothing; prints planned calls and cost estimate).
4. Pilot run, then score and analyze.
5. Final run only after every BLOCKED-HUMAN item above is closed and the supervisor has the freeze manifest.

```
uv run qurylys-research import-dataset tests/fixtures/research/synthetic_pilot_v1
uv run qurylys-research validate synthetic-pilot
echo '{"name":"offline-mock","provider":"mock","model_id":"mock-1"}' > /tmp/cfg.json
uv run qurylys-research freeze /tmp/cfg.json                      # -> config_id
uv run qurylys-research run <config_id> --kind pilot --provider mock --dataset synthetic-pilot --dry-run
uv run qurylys-research run <config_id> --kind pilot --provider mock --dataset synthetic-pilot
uv run qurylys-research score <run_id>
uv run qurylys-research analyze <run_id> --pilot --out-dir ../var/research_exports/offline-mock
```

The mock provider answers every call with an all-null record, so everything scores `missing`; it exercises the plumbing only. The integration test `tests/integration/test_research_e2e.py` runs this chain with a scripted mock in a throwaway database `qurylys_test` (override with `QURYLYS_TEST_DB`).

For the real pilot and final stages the dataset name, provider and model differ, and the hosted gates in the Budget section apply. The audit does not give those exact commands, so none are listed here.

## What this checklist does not claim

- No experiment has been run. No hosted or local model has been run on a real excerpt for this study, and no results exist.
- Numbers in the audit that look like results come from a synthetic fake used only to exercise the code path and must not be cited as findings.
- No gold labels, reviewers, glossary, final or pilot excerpts exist yet.
- Test counts above were re-run on 2026-12-07; the end-to-end run uses a scripted mock, so its numbers are plumbing checks, not findings.

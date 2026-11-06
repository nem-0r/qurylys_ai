# Decision log (defaults adopted 2026-11-03; owner may override any line)

| # | Decision | Status |
|---|---|---|
| D1 | UUIDv7 primary keys (`uuid_utils`) | default-adopted |
| D2 | Money/quantities as decimal strings in API, NUMERIC in DB | default-adopted |
| D3 | One value per field per extraction_run; BoQ lines in `boq_line` | default-adopted |
| D4 | Own thin `LlmProvider` for extraction/research; LangChain only for assistant; LangGraph only for review | default-adopted |
| D5 | Qdrant (source of truth stays Postgres) | default-adopted |
| D6 | Research docs from goszakup.gov.kz (check reuse terms); 2 bilingual reviewers TBD by owner; supervisor resolves disagreements | NEEDS OWNER (reviewers) |
| D7 | Final run = 2 experiments × 540 calls: **E1 hosted model (primary, as in A6; model chosen after pilot by pre-stated criteria, D25)** and **E2 local `qwen3:4b-instruct-2507-q4_K_M` (secondary comparison, D31)**. Hosted key/budget = later human gate. Updated 2026-11-06 (D32); earlier text: "1 cheap hosted model + Qwen3 local" | owner decision 2026-11-06, aligned to A6 |
| D8 | Thesis = Path A; Path B = portfolio/future work | default-adopted |
| D9 | Cut order if late: VLM → OCR → Model Lab; keep RAG + LangGraph (in Armeta job reqs) | default-adopted |
| D10 | VAT: dated table, 12% < 2026-01-01, 16% ≥ 2026-01-01 | adopted (verified) |
| D11 | Research decoding: temperature 0 (top_p 1, Qwen3 thinking off); 3 repetitions then measure serving non-determinism, averaged per excerpt before bootstrap. If the hosted model forbids T=0, record the enforced value before freeze (RESEARCH_DESIGN §12) | NEEDS OWNER (rec: T=0) |
| D12 | Primary contrasts per doc type = paired terminology effect within each language: S1 TERM_RU (RU_V−RU_S), S2 TERM_KZ (KZ_V−KZ_S), S3 TERM_MIX (MIX_V−MIX_S); 3 × 2 strata = 6 primary tests per experiment (Holm, D13). C1 (pooled VARIANT−STANDARD), C2 (KZ_S−RU_S), C3 (MIX_S−RU_S) are **secondary** (CI only, no decision); X1–X4 exploratory; no pooled contract+BoQ headline. H1 = per-language terminology effect (negative Δ expected); language-difference hypotheses H2a/H2b secondary. Updated 2026-11-06; v1 had C1–C3 primary | owner decision 2026-11-06, aligned to A6 (D32); supervisor confirm |
| D13 | Multiplicity: Holm–Bonferroni over the 6 primary tests per experiment (S1–S3 × contract, boq; D12) using bootstrap p-values; all estimates also with unadjusted 95% CI; exploratory unadjusted | NEEDS OWNER (supervisor confirm) |
| D14 | MIXED = alternation of aligned clause/row segments, odd → KZ, even → RU; VARIANT applies language-appropriate glossary variant per segment | NEEDS OWNER (rec: adopt) |
| D15 | VARIANT = all occurrences of all applicable glossary concepts, one frozen variant per concept×language, ≥3 concepts per excerpt, values/structure invariants checked by script | default-adopted |
| D16 | KZ source preference: bilingual original > human translation > MT with full post-edit; never the tested model; bilingual-only sensitivity analysis | default-adopted |
| D17 | Gold: two blind annotators, append-only `gold_label`; agreement on canonical values, thresholds % agreement ≥ 0.90 and κ ≥ 0.80 (categorical); adjudicator = third person, never the author alone | NEEDS OWNER (names of A, B, adjudicator; extends D6) |
| D18 | BoQ `description` is scored against condition-specific gold and is **included in the primary BoQ macro (6 fields: item_code, description, unit, quantity, unit_price, line_total)**, as in A6. Caveat: description gold differs across conditions, so its paired difference partly reflects gold-text change; the description-excluded 5-field macro is a pre-specified sensitivity analysis (exports `ALL_BOQ5`, `EXCL_INFRA_BOQ5`). Contract primary fields stay 7 (currency kept). Updated 2026-11-06; v1 excluded `description` from the primary macro | owner decision 2026-11-06, aligned to A6 (D32) |
| D19 | Party fields strict: legal-form code + name core in accepted forms; ТОО=ЖШС, АО=АҚ etc.; Kazakh letters not folded; lenient name-only exploratory | default-adopted |
| D20 | BoQ excerpts 5–10 lines with printed position numbers; line matching by item_code then order; spurious lines reported separately | default-adopted |
| D21 | Infra errors retried ≤ 3 attempts (all logged in `llm_call_ledger`); model failures never retried; primary analysis counts infra failures as failures, sensitivity excludes them | default-adopted |
| D22 | Prompt: one zero-shot template per doc type, English instructions identical across conditions, output mode per D29/D33 (strict json_schema where supported, else json_object; one mode per experiment, frozen), no glossary hints | superseded in part by D29/D33 (2026-11-06) |
| D23 | Seeds (order, model, bootstrap) derived from SHA-256 of pre-registered strings; full random permutation of 540 calls | default-adopted |
| D24 | Config rows immutable once used (changes = derived config); one analysed final run per frozen config; E1 hosted and E2 local = two configs × 540 (R27) | default-adopted |
| D25 | Pilot = 5 excerpts (2 contracts + 3 BoQ), disjoint source docs, run on both models (90 calls each); hosted model chosen by pre-stated criteria (JSON validity, T=0 support, cost, data terms), not by pilot accuracy | default-adopted |
| D26 | Pre-registration: freeze manifest (hashes only) committed and e-mailed to supervisor before the final run | NEEDS OWNER (supervisor agreement) |
| D27 | `llm_call_ledger` records every model attempt (all purposes); BudgetGuard counts hosted cost + reservations of in-flight attempts; env cap default 3 USD | default-adopted |
| D28 | Excerpt length cap ≤ 1,500 RU tokens (value confirmed in pilot, then frozen); budget computed by formula in RESEARCH_DESIGN §18 with prices filled from provider page | default-adopted |

## Human gates (orchestrator must stop and ask)
- Freezing research config / glossary / normalization.
- Sending any real document to a hosted API.
- Downloading models > 1 GB.
- Hosted spend beyond pilot (> $3 cumulative).
| D29 | Strict output schema: frozen v1 schema requires string values; a numeric JSON value (e.g. total_amount: 1160000) is a schema violation scored invalid_json (RESEARCH_DESIGN §10 row 2). Prompt instructs strings; json_schema strict mode enforced where the provider supports it | default-adopted (owner: confirm before freeze) |
| D30 | Zero-eligible-unit fields dropped per excerpt identically across conditions (ANALYSIS_PLAN §3 step 3) | default-adopted |
| D31 | Local model = `qwen3:4b-instruct-2507-q4_K_M` (Ollama 0.40.14). The `qwen3:4b` tag resolves to the 2507 *thinking* variant whose reasoning cannot be disabled (`reasoning_effort:none`, `think:false`, `/no_think` all tested 2026-11-04 — reasoning leaked into content). Instruct variant verified: no reasoning text, strict json_schema honoured. Freeze must pin the digest (0edcdef34593…) | adopted (verified) |
| D32 | Methodology aligned to A6 (owner decision 2026-11-06, plan not yet frozen): (1) primary contrasts = within-language terminology effects S1–S3 per doc type, 6 Holm tests per experiment; C1–C3 secondary; X1–X4 exploratory (D12). (2) Contract primary fields stay 7 incl. `currency`. (3) BoQ `description` in the primary macro with 5-field sensitivity (D18). (4) E1 hosted primary / E2 local secondary, 2 × 540 calls (D7). Code: analysis_version 2.0.0, scoring_version 1.2.0 (stored 1.1.0 scores are not reused; re-run `score`). Remaining differences from A6 and their validity impact: [RESEARCH_DEVIATIONS_FROM_A6.md](RESEARCH_DEVIATIONS_FROM_A6.md) | adopted (owner); supervisor to be informed |
| D33 | A6 gaps closed in protocol: selection ≥3 projects, construction-experienced reviewer, supporting spans, full ethics section, single output-mode policy per experiment | adopted |
| D34 | Coverage caps default: max 5 excerpts per project and 10 per template per doc type (configurable in the dataset manifest); minimums 3 projects / 2 templates per doc type are fixed | default-adopted 2026-11-06 (owner may override before selection) |

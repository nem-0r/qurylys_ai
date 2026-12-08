# Analysis Plan — Path A Terminology Benchmark

Status: Draft v2 (2026-11-06; v1 was 2026-11-03). v2 aligns the confirmatory family and the BoQ primary fields to the owner's approved methodology document A6 (decision D32, change log at the end; differences from A6 that remain: [RESEARCH_DEVIATIONS_FROM_A6.md](RESEARCH_DEVIATIONS_FROM_A6.md)). The plan was not frozen at the time of the change. **This file is hashed at freeze** (RESEARCH_DESIGN §15.2); after freeze it is not edited. It is written to be implementable without further decisions. Applies identically to each experiment (E1 hosted, E2 local); experiments are never pooled.

## 1. Inputs

| Symbol | Meaning |
|---|---|
| T ∈ {contract, boq} | doc type (stratum) |
| D_T | final excerpts of type T, n_T = 15 |
| K | conditions {RU_S, RU_V, KZ_S, KZ_V, MIX_S, MIX_V} |
| R | repetitions {0, 1, 2} |
| F_T | primary fields. contract: 7 fields (contract_number, contract_date, customer, contractor, total_amount, currency, completion_deadline); boq: 6 fields (item_code, description, unit, quantity, unit_price, line_total). BoQ `description` is scored against **condition-specific gold**; caveat in §7 and a description-excluded 5-field sensitivity macro (§7) |
| G_{d,f} | gold units of field f in excerpt d: one for contract fields; one per gold line (`line_key`) for BoQ fields; units with status `excluded` are removed for **all** conditions (decided before freeze) |
| u_{d,k,r,f,g} | unit score ∈ {0, 1} from `field_score.is_correct` (scoring version frozen) |

Only runs with `kind = final` and the frozen config are read. A run that is not `completed` (540/540 terminal) is reported as incomplete with counts; no confirmatory analysis is run on it.

## 2. Analysis variants

| Variant | Rule | Role |
|---|---|---|
| **ALL** | every planned call counts; `infra_failure` and `invalid_json` units score 0 | **primary** |
| EXCL_INFRA | calls with `failure_kind = infra` are dropped; repetition mean over remaining reps; if all 3 reps of (d, k) are infra failures, d is dropped from every contrast involving k | sensitivity |

Both variants are always reported side by side, with the count of infra-failed calls per condition. The BoQ 5-field sensitivity macro (§7) is computed under each variant and exported as `ALL_BOQ5` and `EXCL_INFRA_BOQ5`.

## 3. Aggregation (per experiment, per stratum T)

1. Call-level field score: `s_{d,k,r,f} = (1/|G_{d,f}|) · Σ_{g∈G_{d,f}} u_{d,k,r,f,g}` (BoQ lines weighted equally within the excerpt; each excerpt weighted equally regardless of line count).
2. Repetition mean: `a_{d,k,f} = (1/|R_{d,k}|) · Σ_{r∈R_{d,k}} s_{d,k,r,f}` (R_{d,k} = all 3 in ALL).
3. Excerpt macro: `A_{d,k} = (1/|F_{T,d}|) · Σ_{f∈F_{T,d}} a_{d,k,f}`, where `F_{T,d}` is the set of primary fields (BoQ: all six, `description` included) with ≥1 eligible (non-excluded) gold unit in excerpt d. A field with zero eligible units in d is dropped from d's macro **identically in all six conditions** (pairing preserved); it never stops the analysis. Missing planned repetitions or units, by contrast, make the run incomplete and block confirmatory analysis.
4. Condition accuracy: `Acc_T(k) = (1/n_T) · Σ_d A_{d,k}`; per field `Acc_T(k, f) = (1/n_T) · Σ_d a_{d,k,f}`.
5. Marginals: language `Acc_T(L) = mean_d mean_{t∈{S,V}} A_{d,L_t}`; terminology `Acc_T(t) = mean_d mean_{L} A_{d,L_t}`.
6. Contrast c defined by a weight vector w_c over K (Σ w = 0): per-excerpt `δ_{d,c} = Σ_k w_c(k) · A_{d,k}`, estimate `Δ_c = (1/n_T) · Σ_d δ_{d,c}`, reported in **percentage points** (×100). Per-field contrasts use a_{d,k,f} in place of A_{d,k}.

## 4. Contrasts

| ID | Family | Weights w (non-zero) | Hypothesis |
|---|---|---|---|
| S1 TERM_RU | **primary** | RU_V +1, RU_S −1 | H1 (RU) |
| S2 TERM_KZ | **primary** | KZ_V +1, KZ_S −1 | H1 (KZ) |
| S3 TERM_MIX | **primary** | MIX_V +1, MIX_S −1 | H1 (MIX) |
| C1 TERM | secondary | RU_V, KZ_V, MIX_V: +1/3; RU_S, KZ_S, MIX_S: −1/3 | — (descriptive pooled terminology effect) |
| C2 KZ−RU | secondary | KZ_S: +1; RU_S: −1 | — (descriptive language difference, formerly H2a/H2b) |
| C3 MIX−RU | secondary | MIX_S: +1; RU_S: −1 | — (descriptive language difference, formerly H2a/H2b) |
| X1 INT_KZ | exploratory | KZ_V +1, KZ_S −1, RU_V −1, RU_S +1 | H3 |
| X2 INT_MIX | exploratory | MIX_V +1, MIX_S −1, RU_V −1, RU_S +1 | H3 |
| X3 LANG_KZ_marg | exploratory | KZ_S, KZ_V +1/2; RU_S, RU_V −1/2 | — |
| X4 LANG_MIX_marg | exploratory | MIX_S, MIX_V +1/2; RU_S, RU_V −1/2 | — |

Primary family = {S1, S2, S3} × {contract, boq} = **6 tests per experiment** (the paired terminology effect within each language condition, per doc type; this is the A6 primary comparison). C1–C3 were primary in v1 and are **secondary** since v2 (D12/D32): CIs reported, no confirmatory decision. Per-field versions of any contrast are secondary. Contrast IDs S1–S3 keep their v1 names; only their family changed. Sign convention: Δ = first-named minus reference; negative Δ = lower accuracy in the first-named condition. For S1–S3 the expected sign under H1 is negative (VARIANT lower than STANDARD).

## 5. Bootstrap (document-level, paired, stratified)

Parameters: `B = 2000`; `bootstrap_seed` from the frozen config; RNG `numpy.random.Generator(PCG64(SeedSequence([bootstrap_seed, stratum_index])))` with stratum_index contract = 0, boq = 1; quantiles `numpy.quantile(x, q, method="linear")`.

```text
for each stratum T (independently):
    M  := array (n_T, |K|)          # A_{d,k}; rows sorted by sample_id
    Mf := array (n_T, |K|, |F_T|)   # a_{d,k,f}
    rng := Generator(PCG64(SeedSequence([bootstrap_seed, stratum_index(T)])))
    for b in 1..B:
        idx := rng.integers(0, n_T, size=n_T)   # resample EXCERPTS with replacement
        # pairing preserved: the same idx rows are used for every condition,
        # every contrast and every field in replicate b
        for each statistic θ (Acc_T(k), Acc_T(k,f), Δ_c, Δ_c per field):
            θ*_b := θ computed on M[idx] / Mf[idx]
    CI95(θ)     := quantile(θ*, [0.025, 0.975])
    p_boot(Δ_c) := min(1, 2 · min( (1 + #{b: Δ*_b ≤ 0}) / (B + 1),
                                   (1 + #{b: Δ*_b ≥ 0}) / (B + 1) ))
```

Notes: repetitions are already averaged (§3 step 2), so they are never resampled; strata are never mixed; EXCL_INFRA uses its own M with rows dropped per contrast before resampling. If all θ*_b are equal, the CI is degenerate `[θ, θ]` and is reported as such. Re-running with the same inputs must give byte-identical outputs (AC-09.6).

## 6. Multiple comparisons and interpretation

- Every estimate is reported with its unadjusted 95 % percentile CI.
- Confirmatory decision for the 6 primary tests per experiment (S1, S2, S3 × contract, boq): **Holm–Bonferroni** at family-wise α = 0.05 over p_boot (D13); one Holm family per experiment and analysis variant, spanning both strata. A hypothesis is "supported for (T, language)" if its Holm-adjusted p < 0.05 and the sign is negative (H1); a significant positive sign is reported as "contradicted". The BoQ sensitivity rows (`*_BOQ5`) are outside the Holm family and carry no decision.
- E1 and E2 are separate families; no cross-experiment test.
- Secondary (C1–C3 and all per-field contrasts), exploratory (X1–X4) and sensitivity contrasts: CIs only, labelled; no adjusted decisions; no claim of support.
- Wording rule: a CI including 0 is "no difference detected at n = 15", never "no effect".

## 7. Descriptive and exploratory outputs

- Error categories: counts and proportions over all scored units per T × k (and per field); all 7 categories incl. `none` and `infra_failure`, zero counts shown; counts sum to the planned total.
- Spurious BoQ lines per call (mean, total) per condition.
- Repetition consistency: share of (d, k, f, g) where all three runs give the same normalised prediction (invalid JSON / no value = None), per T × k. Positions with an infra-failed or missing run are incomplete: excluded from the share and counted separately (`n_incomplete`). Positions where all three runs are None (e.g. 3 × invalid JSON) count as consistent and are also reported separately (`n_consistent_all_none`), so consistent failure is visible.
- `description` accuracy per condition (condition-specific gold); it is part of the primary BoQ macro (6 fields).
- **Sensitivity analysis, BoQ macro without `description` (5 fields: item_code, unit, quantity, unit_price, line_total).** Rationale (caveat): `description` gold text differs across conditions (the variant term may legitimately be part of it), so its paired STANDARD→VARIANT difference partly reflects the change of gold text, not only the model's behaviour. The 5-field macro is recomputed for all contrasts and both variants over the same excerpts, with the same bootstrap stream (same seed and stratum index, hence the same resampled excerpts as the primary BoQ analysis), and exported as analysis variants `ALL_BOQ5` / `EXCL_INFRA_BOQ5` (macro layer only, family `sensitivity`, no p_holm, no decision). A conclusion on a BoQ primary test is called robust only if the 5-field estimate has the same sign; divergence is reported, not resolved.
- Party lenient (name core only) accuracy.
- Bilingual-original-only subset: S1–S3 and C1–C3 estimates and CIs.
- MIXED by segment language of the gold value (KZ vs RU segment), per field.
- Substitution density vs per-excerpt δ_{C1} (scatter, no test; C1 is the pooled per-excerpt terminology effect).
- Annotation agreement per field (percent, κ where categorical), counts of adjudications and exclusions.

## 8. Output tables and figures

Tables (per experiment, per stratum): T1 dataset (items, construction method, substitution counts, exclusions); T2 annotation agreement; T3 run completeness (planned / terminal / infra / invalid_json per condition, tokens, cost); T4 condition accuracy with CI (ALL and EXCL_INFRA); T5 field × condition accuracy; T6 primary contrasts S1–S3 (Δ pp, CI, p_boot, p_Holm, decision); T7 secondary (C1–C3)/exploratory/sensitivity contrasts (BoQ 5-field); T8 error-category distribution; T9 E1 vs E2 side by side (descriptive).

Figures: F1 dot-and-whisker accuracy by condition, one panel per stratum; F2 forest plot of contrasts (primary highlighted); F3 heatmap field × condition; F4 stacked error categories by condition; F5 paired slopegraph per excerpt, STANDARD → VARIANT per language.

## 9. CSV exports (UTF-8, comma, header row, `.` decimal, no thousands separators)

| File | Columns |
|---|---|
| `calls.csv` | experiment_id, config_id, run_id, run_kind, freeze_sha256, call_id, order_position, sample_id, doc_type, condition, language, terminology, repetition, attempts, outcome, failure_kind, finish_reason, input_tokens, output_tokens, cost_usd, latency_ms, rendered_prompt_sha256, raw_text_sha256 |
| `field_scores.csv` | call_id, sample_id, doc_type, condition, language, terminology, repetition, field_name, line_key, match_method, gold_canonical, gold_not_present, predicted_raw, predicted_canonical, grounded, is_correct, error_category, scoring_version |
| `doc_condition_accuracy.csv` | analysis_variant, doc_type, sample_id, condition, field_name (`__macro__` or field), n_reps_used, accuracy |
| `condition_accuracy.csv` | analysis_variant, doc_type, condition, field_name, n_docs, accuracy, ci_low, ci_high |
| `contrasts.csv` | analysis_variant, doc_type, contrast_id, family, field_name, estimate_pp, ci_low_pp, ci_high_pp, B, bootstrap_seed, p_boot, p_holm, decision, n_docs, n_neg, n_zero, n_pos |
| `error_categories.csv` | doc_type, condition, field_name, error_category, count, proportion, denominator |
| `boq_spurious_lines.csv` | call_id, sample_id, condition, repetition, n_pred_lines, n_matched, n_spurious |
| `agreement.csv` | doc_type, field_name, n_units, n_agree, pct_agreement, cohen_kappa, n_adjudicated, n_excluded |
| `manifest.json` | freeze manifest, analysis code commit, ANALYSIS_PLAN sha256, generated_at, row counts per CSV, versions (analysis_version 2.0.0, scoring_version 1.2.0, normalization) |

`analysis_variant` takes the values `ALL`, `EXCL_INFRA` and, for the BoQ macro layer only, `ALL_BOQ5`, `EXCL_INFRA_BOQ5` (§7 sensitivity); `family` takes `primary`, `secondary`, `exploratory`, `sensitivity`.

Accuracy columns are proportions in [0, 1]; contrast columns are percentage points. Every number reported in the thesis must be traceable to one of these files.

## 10. Change log

- v2 (2026-11-06, D32, plan not frozen): primary family changed from {C1, C2, C3} to {S1, S2, S3} (per-language terminology effects, as in A6); C1–C3 secondary; BoQ `description` moved into the primary macro (6 fields) with a 5-field sensitivity analysis; export variants `ALL_BOQ5` / `EXCL_INFRA_BOQ5` and family `sensitivity` added; code versions bumped (analysis_version 2.0.0, scoring_version 1.1.0 → 1.2.0). Not changed: strata, bootstrap (B = 2000, paired, document-level, stratified), Holm over 6 tests, ALL/EXCL_INFRA rule, error categories, exploratory X1–X4.

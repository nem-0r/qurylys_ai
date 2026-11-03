# Analysis Plan — Path A Terminology Benchmark

Status: Draft v1 (2026-11-03). **This file is hashed at freeze** (RESEARCH_DESIGN §15.2); after freeze it is not edited. It is written to be implementable without further decisions. Applies identically to each experiment (E1 hosted, E2 local); experiments are never pooled.

## 1. Inputs

| Symbol | Meaning |
|---|---|
| T ∈ {contract, boq} | doc type (stratum) |
| D_T | final excerpts of type T, n_T = 15 |
| K | conditions {RU_S, RU_V, KZ_S, KZ_V, MIX_S, MIX_V} |
| R | repetitions {0, 1, 2} |
| F_T | primary fields. contract: 7 fields; boq: item_code, unit, quantity, unit_price, line_total (5). `description` is exploratory (§7) |
| G_{d,f} | gold units of field f in excerpt d: one for contract fields; one per gold line (`line_key`) for BoQ fields; units with status `excluded` are removed for **all** conditions (decided before freeze) |
| u_{d,k,r,f,g} | unit score ∈ {0, 1} from `field_score.is_correct` (scoring version frozen) |

Only runs with `kind = final` and the frozen config are read. A run that is not `completed` (540/540 terminal) is reported as incomplete with counts; no confirmatory analysis is run on it.

## 2. Analysis variants

| Variant | Rule | Role |
|---|---|---|
| **ALL** | every planned call counts; `infra_failure` and `invalid_json` units score 0 | **primary** |
| EXCL_INFRA | calls with `failure_kind = infra` are dropped; repetition mean over remaining reps; if all 3 reps of (d, k) are infra failures, d is dropped from every contrast involving k | sensitivity |

Both variants are always reported side by side, with the count of infra-failed calls per condition.

## 3. Aggregation (per experiment, per stratum T)

1. Call-level field score: `s_{d,k,r,f} = (1/|G_{d,f}|) · Σ_{g∈G_{d,f}} u_{d,k,r,f,g}` (BoQ lines weighted equally within the excerpt; each excerpt weighted equally regardless of line count).
2. Repetition mean: `a_{d,k,f} = (1/|R_{d,k}|) · Σ_{r∈R_{d,k}} s_{d,k,r,f}` (R_{d,k} = all 3 in ALL).
3. Excerpt macro: `A_{d,k} = (1/|F_{T,d}|) · Σ_{f∈F_{T,d}} a_{d,k,f}`, where `F_{T,d}` is the set of primary fields with ≥1 eligible (non-excluded) gold unit in excerpt d. A field with zero eligible units in d is dropped from d's macro **identically in all six conditions** (pairing preserved); it never stops the analysis. Missing planned repetitions or units, by contrast, make the run incomplete and block confirmatory analysis.
4. Condition accuracy: `Acc_T(k) = (1/n_T) · Σ_d A_{d,k}`; per field `Acc_T(k, f) = (1/n_T) · Σ_d a_{d,k,f}`.
5. Marginals: language `Acc_T(L) = mean_d mean_{t∈{S,V}} A_{d,L_t}`; terminology `Acc_T(t) = mean_d mean_{L} A_{d,L_t}`.
6. Contrast c defined by a weight vector w_c over K (Σ w = 0): per-excerpt `δ_{d,c} = Σ_k w_c(k) · A_{d,k}`, estimate `Δ_c = (1/n_T) · Σ_d δ_{d,c}`, reported in **percentage points** (×100). Per-field contrasts use a_{d,k,f} in place of A_{d,k}.

## 4. Contrasts

| ID | Family | Weights w (non-zero) | Hypothesis |
|---|---|---|---|
| C1 TERM | primary | RU_V, KZ_V, MIX_V: +1/3; RU_S, KZ_S, MIX_S: −1/3 | H1 |
| C2 KZ−RU | primary | KZ_S: +1; RU_S: −1 | H2a |
| C3 MIX−RU | primary | MIX_S: +1; RU_S: −1 | H2b |
| S1 TERM_RU | secondary | RU_V +1, RU_S −1 | — |
| S2 TERM_KZ | secondary | KZ_V +1, KZ_S −1 | — |
| S3 TERM_MIX | secondary | MIX_V +1, MIX_S −1 | — |
| X1 INT_KZ | exploratory | KZ_V +1, KZ_S −1, RU_V −1, RU_S +1 | H3 |
| X2 INT_MIX | exploratory | MIX_V +1, MIX_S −1, RU_V −1, RU_S +1 | H3 |
| X3 LANG_KZ_marg | exploratory | KZ_S, KZ_V +1/2; RU_S, RU_V −1/2 | — |
| X4 LANG_MIX_marg | exploratory | MIX_S, MIX_V +1/2; RU_S, RU_V −1/2 | — |

Primary family = {C1, C2, C3} × {contract, boq} = **6 tests per experiment**. Sign convention: Δ = first-named minus reference; negative Δ = lower accuracy in the first-named condition.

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
- Confirmatory decision for the 6 primary tests per experiment: **Holm–Bonferroni** at family-wise α = 0.05 over p_boot (D13). A hypothesis is "supported for T" if its Holm-adjusted p < 0.05 and the sign matches the stated direction; a significant opposite sign is reported as "contradicted".
- E1 and E2 are separate families; no cross-experiment test.
- Secondary and exploratory contrasts: CIs only, labelled; no adjusted decisions; no claim of support.
- Wording rule: a CI including 0 is "no difference detected at n = 15", never "no effect".

## 7. Descriptive and exploratory outputs

- Error categories: counts and proportions over all scored units per T × k (and per field); all 7 categories incl. `none` and `infra_failure`, zero counts shown; counts sum to the planned total.
- Spurious BoQ lines per call (mean, total) per condition.
- Repetition consistency: share of (d, k, f, g) where all available reps give the same normalised prediction, per T × k.
- `description` accuracy per condition (condition-specific gold); BoQ macro with `description` included (6 fields).
- Party lenient (name core only) accuracy.
- Bilingual-original-only subset: C1–C3 estimates and CIs.
- MIXED by segment language of the gold value (KZ vs RU segment), per field.
- Substitution density vs per-excerpt δ_{C1} (scatter, no test).
- Annotation agreement per field (percent, κ where categorical), counts of adjudications and exclusions.

## 8. Output tables and figures

Tables (per experiment, per stratum): T1 dataset (items, construction method, substitution counts, exclusions); T2 annotation agreement; T3 run completeness (planned / terminal / infra / invalid_json per condition, tokens, cost); T4 condition accuracy with CI (ALL and EXCL_INFRA); T5 field × condition accuracy; T6 primary contrasts (Δ pp, CI, p_boot, p_Holm, decision); T7 secondary/exploratory contrasts; T8 error-category distribution; T9 E1 vs E2 side by side (descriptive).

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
| `manifest.json` | freeze manifest, analysis code commit, ANALYSIS_PLAN sha256, generated_at, row counts per CSV |

Accuracy columns are proportions in [0, 1]; contrast columns are percentage points. Every number reported in the thesis must be traceable to one of these files.

# Research Design — Terminology Variation and LLM Field Extraction (Path A)

Status: Draft v2 for supervisor review (2026-11-06; v1 2026-11-03). v2 aligns hypotheses, primary contrasts, BoQ fields and model roles with the owner's approved methodology document A6 (D32); the plan was not frozen at that time. Remaining differences from A6 are listed in [RESEARCH_DEVIATIONS_FROM_A6.md](RESEARCH_DEVIATIONS_FROM_A6.md). Becomes binding at **freeze** (section 15); after freeze only the deviations log (section 15.3) may change.
Companion spec: [ANALYSIS_PLAN.md](ANALYSIS_PLAN.md) (formulas, bootstrap, exports). Storage: [DATA_MODEL.md](DATA_MODEL.md) research section. Decisions: [DECISIONS.md](DECISIONS.md) D11–D33. The A6 gaps listed as open in the deviations log (reviewers, selection coverage, supporting spans, ethics, output mode) are closed in this version (D33; sections 4.1, 4.2, 7, 12, 15.1, 17).

## 1. Research question

> How does Russian–Kazakh terminology variation affect the field-level accuracy of LLM-based structured information extraction from construction contracts and bills of quantities (BoQ) in Kazakhstan?

Design: quantitative, paired, controlled benchmark. Each base excerpt is presented to the model under six conditions that differ **only** in language (RU / KZ / MIXED) and terminology (STANDARD / VARIANT); the gold values are identical across conditions by construction, so any accuracy difference within an excerpt is attributable to the condition. Path A only: verified digital text, no OCR (ADR-003). Path B results are never combined with these.

## 2. Hypotheses

All tests are two-sided; the expected direction is stated for interpretation. Each hypothesis is evaluated **separately for contracts and for BoQ** (no pooled headline, section 11). Primary contrasts are the paired terminology effects **within** each language condition, as in A6 (D12, D32).

| ID | Statement | Contrast (per doc type) | Status |
|---|---|---|---|
| H1 | Within a language condition, VARIANT terminology lowers field accuracy relative to STANDARD terminology (negative Δ expected). Tested separately for RU (H1-RU), KZ (H1-KZ) and MIXED (H1-MIX). | S1 TERM_RU = RU_V − RU_S; S2 TERM_KZ = KZ_V − KZ_S; S3 TERM_MIX = MIX_V − MIX_S | Primary (3 × 2 strata = 6 tests, Holm) |
| H2a | Kazakh text yields lower field accuracy than Russian text (STANDARD terminology). | C2 = KZ_S − RU_S | Secondary (CI only) |
| H2b | Mixed RU/KZ text yields lower field accuracy than Russian text (STANDARD terminology). | C3 = MIX_S − RU_S | Secondary (CI only) |
| H3 | The terminology effect is larger in KZ and MIXED than in RU (interaction). | X1 = (KZ_V − KZ_S) − (RU_V − RU_S); X2 = (MIX_V − MIX_S) − (RU_V − RU_S) | **Exploratory** |

Why H3 is exploratory: with n = 15 excerpts per doc type an interaction contrast has roughly twice the variance of a main contrast; it is reported with intervals but no confirmatory claim is made. H2a/H2b were primary in v1 and are secondary since D32: they are language comparisons on different texts (translation artefacts, section 16), not the paired terminology manipulation the research question is about.

Secondary (descriptive, CI, no multiplicity adjustment, no confirmatory decision): C1 = pooled terminology effect (mean of the three per-language effects); C2, C3 (H2a/H2b); per-field versions of every contrast; language marginals averaged over terminology.

Sensitivity: BoQ contrasts recomputed on the 5-field macro without `description` (section 3.1; ANALYSIS_PLAN §7).

## 3. Units of analysis

| Level | Definition |
|---|---|
| Base excerpt (document, `research_sample`) | **Unit of resampling and inference.** 15 contracts + 15 BoQ in the final set. |
| Condition text (`sample_variant`) | One of 6 texts per excerpt. |
| Call | One model request for (excerpt, condition, repetition). 30 × 6 × 3 = **540 per experiment**. |
| Scored unit | (call, field) for contracts; (call, field, gold line) for BoQ. |

Repetitions are technical replicates nested in (excerpt, condition) and are averaged **before** bootstrap; they never increase n.

Two experiments, each with its own frozen config and its own 540-call run (2 × 540 = 1,080 final calls): **E1 = one hosted model (primary experiment, as in A6: one hosted LLM API, 540 calls)**, **E2 = local `qwen3:4b-instruct-2507` via Ollama (secondary comparison, not part of A6)** (D7, D31, D32). Hosted key and budget are a later human gate; until E1 has run, no A6-conforming result exists. Results are reported per experiment; E1 vs E2 is a descriptive comparison only (two models do not support claims about model families).

### 3.1 Extraction schema

Contract (7 fields, one value each): `contract_number`, `contract_date`, `customer`, `contractor`, `total_amount`, `currency`, `completion_deadline`. (A6 lists six; `currency` is kept as a seventh field by owner decision, D32 / deviations doc.)
BoQ (per line, 6 fields): `item_code`, `description`, `unit`, `quantity`, `unit_price`, `line_total`.

`description` is condition-dependent (the variant term may legitimately be part of it), so it has no language-invariant gold. It is scored against condition-specific gold and is **included in the primary BoQ macro-average (6 fields)**, as in A6 (D18, D32). **Caveat:** because the description gold text differs across conditions, its paired STANDARD→VARIANT difference partly reflects the change of gold text, not only model behaviour; the description-excluded 5-field macro (`item_code`, `unit`, `quantity`, `unit_price`, `line_total`) is therefore reported as a pre-specified sensitivity analysis (ANALYSIS_PLAN §7). Gold for `description` is required for every line in every condition text and must be excluded in all conditions or none (checked at freeze).

## 4. Dataset and excerpt selection

### 4.1 Sources and selection rule
- Source: publicly accessible public procurement documents (goszakup.gov.kz) for construction works, plus permission-granted documents. Only documents whose access and reuse terms permit research use are candidates. For each source document the following is recorded: source URL, date obtained, reuse terms (D6). Synthetic texts are used only for software tests, never in the final set.
- **Final set composition (A6):** 30 excerpts = 15 contracts + 15 BoQ, covering **at least three distinct projects** (`source_project`) and **multiple templates** (at least two distinct `template_id` values per doc type). Every excerpt has a `source_doc_group`, a `source_project` and a `template_id` in the manifest.
- Selection is **rule-based and fixed before any model call on the candidate**: iterate candidates in a stated deterministic order (e.g. ascending procurement id within a stated date window) and take the first that meet all eligibility criteria. No selection by perceived difficulty and no replacement after seeing model output.
- **Coverage rule (applied in the same fixed order):** a candidate is skipped only for coverage, never for its content or any model output, if accepting it would exceed a cap per doc type: at most 5 excerpts from one `source_project` (15 excerpts then span at least 3 projects) and at most 10 from one `template_id` (at least 2 templates). *Cap values are proposed here and must be confirmed by the owner before the first candidate is inspected; they are part of the frozen selection rule.* If the candidates in the window cannot satisfy the rule, selection stops and the owner decides; the decision is recorded in the deviations log.
- Eligibility (contract): digital text layer verified by a human; contains all 7 fields or explicitly lacks one (annotated `NOT_PRESENT`); a KZ version exists (preferred) or can be produced per 5.2; at least 3 glossary concepts occur (5.3).
- Eligibility (BoQ): 5–10 contiguous work lines with printed position numbers (`item_code`), unit, quantity, unit price and line total per line; at least 3 glossary concepts occur.
- Excerpt cut: contract = preamble (number, date, parties) + price clause + deadline clause, joined by a fixed marker `[...]`; BoQ = table header + 5–10 contiguous lines (+ total row if printed). Length cap: ≤ 1,500 tokens in RU under the E1 tokenizer (measured in pilot; cap value frozen).
- Pilot: **5 separate excerpts (2 contracts + 3 BoQ), each from a different source document, from source documents disjoint from the final 30** (different procurement, different file hash). Enforced by `source_doc_group` and hash check at freeze (DATA_MODEL `research_sample`).

### 4.2 Anonymisation
Person names, IIN, phone numbers, e-mail, bank details (IBAN, BIK) are replaced with format-valid synthetic placeholders, consistently across all 6 conditions. Company names and BINs are replaced with synthetic but realistic values (also reduces training-data memorisation, section 16). Values that are field targets (numbers, dates, amounts) are **not** altered after gold labelling begins. Signatures, contact details and confidential commercial information are removed before any API submission (section 17.2). Because target values cannot be altered, a document whose target values are confidential under its terms is excluded rather than anonymised.

## 5. Construction of the six conditions

### 5.1 Overview

| Condition | Construction |
|---|---|
| RU_STANDARD | Verified Russian source text (the reference). |
| KZ_STANDARD | Official Kazakh version of the same document (`bilingual_original`), else translation per 5.2. |
| MIXED_STANDARD | Formal alternation rule (5.4) over aligned RU/KZ STANDARD segments. |
| L_VARIANT (L ∈ RU, KZ, MIXED) | L_STANDARD with frozen glossary substitution (5.3). |

Invariants checked by script for every condition text (failure blocks the item):
1. Every gold value's surface form (or an accepted form, 8.3) occurs in the text.
2. Digit sequences, dates, amounts, item codes, and party name cores are byte-identical to RU_STANDARD (or the accepted KZ form).
3. Structure preserved: same number of lines/rows, same table delimiters, same order of value-bearing segments.
4. VARIANT differs from its STANDARD only inside logged substitution spans.

### 5.2 Kazakh text
Preference order (D16): (1) official bilingual original from the same source; (2) human translation by a bilingual annotator; (3) machine translation with full human post-editing. The model under test (and its family) is never used to translate. Method stored per variant (`construction_method`); a sensitivity analysis restricted to `bilingual_original` items is pre-registered as exploratory. BoQ excerpts are often RU-only, so a larger translated share is expected for BoQ — reported.

### 5.3 VARIANT: glossary substitution protocol
- **Which terms**: every glossary concept (section 6) that occurs in the STANDARD text.
- **How many**: *all* occurrences of *all* applicable concepts are substituted (no sampling, no researcher choice). Eligibility requires ≥ 3 distinct concepts per excerpt; the substitution count per excerpt is stored and reported (substitution density).
- **Mapping**: exactly one frozen variant form per concept per language. Inflection: the annotator inflects the variant to the grammatical context (RU case/number; KZ case/possessive suffixes); the logged span records lemma and surface form.
- **Must preserve**: values, value-bearing tokens, punctuation around values, line/row structure, order. Substitution is never applied inside a value (exception: `unit` values, which are terminology by nature and whose canonical value is invariant, 8.2).
- **Procedure**: script proposes spans (lemma match) → annotator applies inflected variant → invariant checker (5.1) → second annotator confirms "same meaning in context" for each span → stored with `substitution_log`.

### 5.4 MIXED: formal rule (D14, NEEDS OWNER)
Segment the aligned RU/KZ STANDARD texts: contract = sentence-level clause segments (alignment done once by the annotator); BoQ = header + one segment per table row. Segment i (1-based) is taken from **KZ if i is odd, RU if i is even**. Value forms follow the language of their segment. MIXED_VARIANT applies the language-appropriate glossary variant inside each segment. The segment-language map is stored, so the language in which each gold value appears is known (exploratory breakdown).
Alternative considered: "KZ matrix with Russian terms" (KZ text where glossary concepts appear in Russian). More naturalistic for code-switching, but it collapses MIXED into a terminology manipulation and confounds H2b with H1. Rejected as primary; may be noted as future work.

## 6. Glossary design

- Entry: `concept_key`, `language`, `standard_form`, `variant_form`, `field_scope` (fields whose cue it is), `category` (role label, document label, field label, BoQ header, unit), `attestation` (where the variant is used in real KZ documents/norms/dictionaries), reviewer ratings.
- Scope: cue terms that signal *where* a field value is (e.g. party role labels, "contract price", "completion deadline", BoQ column headers, unit names). Target 20–40 concepts per language.
- Validity criteria (both annotators must agree on each): (a) variant attested in real Kazakhstani construction/legal usage; (b) same meaning in the excerpt context — no change of legal role. Example of an **invalid** pair: *Заказчик → Застройщик* (different legal roles). Illustrative candidates to validate: RU *Подрядчик → Исполнитель работ*, *Цена договора → Стоимость работ по договору*; KZ *Шарт → Келісімшарт*, *Мердігер → Орындаушы*; units *м³ → куб. м / текше метр*.
- Inter-annotator agreement on glossary validity (percent agreement) is reported. The glossary is frozen (hashed) before gold labelling of final items starts; pilot may change it (section 14).

## 7. Gold annotation protocol

- **Annotators**: two bilingual (RU/KZ) annotators A and B, blind to each other and to all model outputs (D6, D17). **At least one of A and B has construction-document experience**, recorded in the reviewer record before labelling starts. Annotation is independent (no shared labels before both exist). If the author must be one annotator, this is disclosed. **Adjudicator: a third person (supervisor or third bilingual expert), never the author alone**; the author is never the adjudicator of units they labelled.
- **Supporting spans**: for every gold value the annotator also records the **supporting span**, i.e. the exact text span in the source text (RU_STANDARD or KZ_STANDARD for language-invariant fields; the condition text for condition-specific `description`) from which the value was taken, with character offsets. Spans are stored with the `gold_label` row (a `supporting_span` field to be added to DATA_MODEL before labelling). This is **in addition to** the automatic value-occurrence check (5.1 invariant 1), which only tests that the value occurs in each condition text; the span shows that the labelled value comes from the intended occurrence (e.g. not a second date). Span and value disagreements are both resolved by adjudication. `NOT_PRESENT` labels have no value span.
- **What is labelled**: canonical values per base excerpt (language-invariant fields, labelled once per excerpt with reference to RU_STANDARD and KZ_STANDARD), BoQ gold lines (`line_key`, row order, `item_code`), accepted party-name forms (8.3), and condition-specific `description` per condition text. A field may be labelled `NOT_PRESENT`; `AMBIGUOUS` leads to exclusion of that gold unit for all conditions, decided and recorded **before freeze**.
- **Storage**: every label is an append-only `gold_label` row (annotator, role, raw and canonical value, guideline version, timestamp). Corrections add rows; nothing is updated. The resolved `gold_annotation` references the labels it was derived from.
- **Agreement**: computed on canonical values after the frozen normalisation (section 8), per field: percent agreement (primary, appropriate for open-valued fields where chance agreement ≈ 0) and Cohen's κ for categorical fields (`currency`, `unit`, NOT_PRESENT flag). The agreement report is generated **before any adjudication starts**; adjudication does not change or overwrite it.
- **Thresholds** (fixed before labelling): per field percent agreement ≥ 0.90 and κ ≥ 0.80 where applicable. Below threshold → guideline revision and blind re-labelling of that field for all items. Observed numbers are reported, whatever they are.
- **Resolution**: agree → `agreed`; disagree → adjudicator decides with written rationale (`adjudicated`); original labels kept. Gold is locked before freeze.

## 8. Canonical values and normalisation

The same frozen normaliser `norm_f` is applied to gold and prediction. Global steps for all strings: Unicode NFC; NBSP / narrow NBSP → space; whitespace collapsed; dash variants (‐ ‑ – —) → `-`; trim.

### 8.1 Per-field map

| Field | Canonical form | Normalised (equivalent) | NOT normalised (counts as different) |
|---|---|---|---|
| contract_number, item_code | uppercase string | prefixes `№`, `N`, `No`, `No.`, `#` removed; spaces removed; Cyrillic/Latin homoglyphs (А В Е К М Н О Р С Т У Х) → Latin; trailing `.` removed (item_code) | different digits/letters; missing segments (`12/3` ≠ `12`) |
| contract_date | ISO `YYYY-MM-DD` | `15.03.2025`, `15/03/2025`, `«15» марта 2025 г.`, `2025 жылғы 15 наурыз`, ISO; RU and KZ month names (қаңтар … желтоқсан, genitive RU forms) | two-digit years; dates in words; day/month swaps |
| completion_deadline | `DATE:YYYY-MM-DD` or `DUR:<n>:<D|M>:<calendar|working|unspecified>` | date formats as above; `90 (девяносто) календарных дней`, `90 күнтізбелік күн` → `DUR:90:D:calendar` | duration ↔ date conversion; numbers in words only |
| total_amount, quantity, unit_price, line_total | `Decimal`, normalised (trailing zeros dropped) | separators: space, NBSP, `'`; decimal comma; `1.160.000,00`; currency words/signs stripped | arithmetic of any kind (no VAT add/remove, no qty × price); amounts in words; rounding |
| currency | ISO 4217 | `тенге`, `теңге`, `тг`, `₸`, `KZT` → `KZT`; `руб.` → `RUB`; `USD`, `$`, `доллар` → `USD` | — |
| customer, contractor | `(legal_form_code, name_core)` | quotes `«» “” „ " '` removed; casefold; `ё → е`; legal form detected as abbreviation or full form, RU/KZ/Latin, prefix or suffix: ТОО = ЖШС = LLP; АО = АҚ = JSC; ИП = ЖК = IE; ГУ = ММ; РГП = РМК; ГКП = МКК; ГККП = МКҚК | Kazakh letters ә ғ қ ң ө ұ ү һ і are **not** folded to Russian lookalikes; no abbreviation expansion of the name itself; name core must equal an accepted form (8.3) |
| unit | code from a frozen lexicon | `м3`, `м³`, `куб. м`, `м.куб`, `текше метр` → `m3`; `м2`, `м²`, `кв. м`, `шаршы метр` → `m2`; `м`, `п.м.`, `пог. м`, `метр`, `қума метр` → `m`; `т`, `тн`, `тонна` → `t`; `кг` → `kg`; `шт`, `дана` → `pcs`; `компл`, `жиынтық` → `set`; `чел.-ч`, `адам-сағ` → `man_h` | unit conversion (100 кг ≠ 0.1 т); `m` ≠ `m2`; unknown units kept as normalised raw text |
| description (primary BoQ field, condition-specific gold) | casefolded string | NFC, `ё → е`, whitespace, trailing punctuation | anything else; compared to the gold of the same condition text |

`total_amount` is the contract price figure as stated (guideline: the figure labelled as the total contract price, incl. VAT if so stated). The scorer never computes VAT (cf. product rule R38, which is a validation concern, not a scoring one).

### 8.2 Normaliser governance
The map is code + a versioned lexicon file, both hashed at freeze. Pilot outputs may add mappings that are *formatting* equivalents; mappings that would hide terminology errors (e.g. folding Kazakh letters, accepting a wrong unit) are prohibited. Every change before freeze is logged with its trigger.

Normalizer 1.3.0 (2026-11-05) fixes two numeric correctness defects: decimal
canonicalization retains every significant digit independently of the active Decimal
precision, and thousands groups must contain exactly three digits after the initial
1–3 digit group. Malformed forms such as `1.2.3` and `12,34,56` remain different from
`123` and `123456`. A single decimal comma retains its existing protocol meaning.
The trigger was deterministic counterexamples where incorrect predictions previously
received credit. This changes the normalization hash for new configurations; existing
frozen configurations, raw outputs and stored results are not rewritten or relabelled.

### 8.3 Accepted party-name forms
Annotators record each surface form of a party's name core that appears in any of the six condition texts of that excerpt (e.g. `Курылыс` in RU, `Құрылыс` in KZ). A prediction is correct if its legal form code matches and its normalised core is in that set. Forms not present in the inputs are never accepted. A lenient "name core only" accuracy is reported as exploratory.

## 9. BoQ line matching (deterministic)

Gold lines have `line_key` (L01 …), row order and canonical `item_code`. For each call:
1. Parse predicted lines in output order (index 0…m−1).
2. Pass 1 — **by item_code**: for gold lines in row order, match the first unmatched predicted line whose `norm(item_code)` equals the gold item_code.
3. Pass 2 — **by order**: remaining unmatched gold lines (row order) are paired with remaining unmatched predicted lines (output order) position by position. Since matching 1.1.0 (2026-12-07), a predicted line with none of `quantity`, `unit`, `unit_price`, `line_total` (e.g. a section heading emitted as a line) is never used in pass 2; it stays spurious. This keeps the one-row thesis excerpt (column header + section heading + one item row) from pairing its gold row with the heading.
4. Unmatched gold line → every field of it is scored `missing`. Unmatched predicted line → **spurious line**, counted per call and reported separately; it does not change field denominators.

## 10. Scoring and error categories

Scoring is deterministic from stored raw outputs. For each scored unit with gold g (canonical or NOT_PRESENT) and prediction p (null if key absent, null, or empty after normalisation), categories are assigned in this order — first match wins:

| # | Category | Rule | Correct? |
|---|---|---|---|
| 1 | `infra_failure` | Call has no model output after the retry policy (timeout, network, 5xx, 429, auth) — `failure_kind = infra`. | no |
| 2 | `invalid_json` | Output is not parseable JSON, or does not validate against the output schema (wrong top-level type, missing required container, truncated). Applies to **every** unit of that call. | no |
| 3 | `none` (correct) | g ≠ NOT_PRESENT and norm_f(p) = g; or g = NOT_PRESENT and p is null. | yes |
| 4 | `missing` | g ≠ NOT_PRESENT and p is null. | no |
| 5 | `wrong_field` | p ≠ null and there is another field f′ in the same record (contract: other 6 fields; BoQ: other fields of the same matched line) with gold g′ ≠ NOT_PRESENT and norm_f′(p) = g′. | no |
| 6 | `hallucinated` | p ≠ null and p is **not grounded**: norm_f(p) ∉ Cand_f(text), the set of values the frozen scanner for f's value type finds in that condition's input text (strings: normalised substring, length ≥ 2). | no |
| 7 | `incorrect` | Any other p ≠ null (grounded but wrong, or a value given where gold is NOT_PRESENT and grounded). | no |

Invalid outputs are failures; the denominator is always all planned scored units (BP-09 A1). `infra_failure` is a bookkeeping category, not a model error; it is shown separately (section 12). Grounding is a heuristic and is described as such in the thesis.

## 11. Accuracy, aggregation and stratification

Formulas are in ANALYSIS_PLAN §3. In words: unit scores → per-call field score (BoQ: mean over gold lines) → mean over the 3 repetitions → per-excerpt macro over fields → mean over the 15 excerpts of a doc type. The BoQ macro is over six fields including `description`; the 5-field macro is the sensitivity analysis. Paired differences are computed per excerpt, then averaged; 95 % percentile CI from 2,000 excerpt-level bootstrap resamples with the pairing preserved (same resampled excerpts for every condition). **Contracts and BoQ are always reported separately; there is no pooled headline number.**

## 12. Model configuration

| Parameter | E1 (hosted) | E2 (local) |
|---|---|---|
| Model | one low-cost non-reasoning hosted model, **exact dated snapshot id** (no `latest` alias); chosen after pilot by pre-stated criteria (section 14) | Qwen3 via Ollama, exact tag + model digest + quantisation (download > 1 GB is a human gate) |
| Temperature | **0** (D11) | **0**, Qwen3 thinking disabled (`reasoning_effort: "none" (OpenAI-compatible route; native /api/chat uses think: false)`) |
| top_p | 1 | 1 |
| max output tokens | 2,048 (frozen); `finish_reason = length` with unparseable JSON → `invalid_json` | same; `num_ctx` set explicitly ≥ prompt + 2,048 and checked against `prompt_eval_count` (Ollama truncates silently otherwise) |
| Output mode | **One policy per experiment (D29, D33):** strict `json_schema` decoding where the provider supports it; otherwise `json_object` with the JSON schema stated in the system prompt. The mode is chosen before freeze and frozen in the config (`params.output_mode`). The mode actually used is recorded per call and must be identical for all calls of the experiment; it is never switched per call or after outputs are seen. | `json_schema` via Ollama `format` (verified on the pinned instruct variant, D31); same recording and freeze rules |
| Prompt | one zero-shot template per doc type, **English instructions identical across all 6 conditions**, JSON schema inline, output formats stated (ISO date, plain decimal, ISO currency, unit as written, party with legal form); no glossary hints, no examples from the dataset | same template text |
| Seed | provider seed if supported (`model_seed + r`), recorded | `model_seed + r` |

**Output-mode consequence (D29, D33).** Under strict `json_schema` decoding the decoder prevents many schema violations, so `invalid_json` (section 10) then mainly captures truncation at `max_tokens` and any output that fails validation; under `json_object` it also captures schema violations. `invalid_json` remains a counted failure in both modes. Invalid-output rates are compared only between calls with the same mode. If the E1 provider does not support `json_schema`, all E1 calls use `json_object`, fixed before freeze.

**Temperature decision (D11, NEEDS OWNER; recommended T = 0).** Extraction systems are run with deterministic decoding, and the RQ asks about the accuracy of such a system, not about a sampling distribution. Consequence, stated explicitly: with T = 0, the 3 repetitions measure **run-to-run non-determinism of the serving stack** (hosted batching/floating-point effects; locally they are expected to be identical, which is itself a verification check). The per-excerpt mean over repetitions makes this harmless to inference. If the selected hosted model does not accept T = 0, the provider-enforced value is recorded before freeze and repetitions then measure sampling stochasticity; this is declared, not changed later.
Alternative: T = 0.7 for both. Repetitions would become informative about stochasticity, but accuracy would no longer represent a deployable configuration. Not recommended.

**Retries (D21).** Infra errors: up to 3 attempts per call with exponential backoff; every attempt is logged in `llm_call_ledger` (cost included). Model failures (invalid JSON, schema error, wrong content) are **never** retried — that would be outcome-dependent re-sampling.

## 13. Seeds and randomisation

Three independent seeds per config, derived before freeze from pre-registered strings to rule out seed shopping (D23): `seed = int(SHA-256("qurylys/<experiment>/<purpose>/v1")[:15], 16)` for purpose ∈ {`order`, `model`, `bootstrap`}.
- `call_order_seed`: one full random permutation of all 540 planned calls (excerpts × conditions × repetitions), so condition is not confounded with time, provider drift, rate limiting or local thermal state. A test asserts the order is not grouped by condition (AC-09.9).
- `model_seed`: passed to the model, offset by repetition index.
- `bootstrap_seed`: analysis only (ANALYSIS_PLAN §5).

## 14. Pilot

- **Data**: 5 pilot excerpts (2 contracts, 3 BoQ) × 6 × 3 = 90 calls per model; run for both candidate configs (E1 hosted, E2 local). Pilot excerpts are a separate dataset and are never part of the final analysis.
- **Purpose**: end-to-end pipeline check (resume, ledger, budget stop); JSON validity rate; normaliser and unit-lexicon coverage; glossary feasibility and invariant checker; annotation guidelines and agreement procedure; token counts and cost (section 18); Ollama context/latency; hosted model choice.
- **May change after pilot** (each change logged with its trigger): prompt wording and field descriptions; output schema descriptions; normalisation *formatting* mappings (8.2); glossary entries; annotation guidelines; max_tokens / num_ctx; retry/timeouts; excerpt length cap; choice of hosted model among candidates **by pre-stated criteria only**: (1) JSON validity ≥ 90 % on pilot, (2) supports T = 0 and a dated snapshot, (3) projected final cost within budget, (4) data-retention terms acceptable. Accuracy or effect size on the pilot is **not** a selection criterion.
- **May not change**: RQ, hypotheses, primary contrasts (S1–S3) and their family, primary field sets (contract 7, BoQ 6 incl. `description`) and the 5-field sensitivity macro, the 6 conditions and construction rules, final excerpt selection rule and the selected 30, n, metric, error-category definitions (clarifications only), aggregation, B = 2,000, CI method, multiple-comparison policy.
- **No model calls on final excerpts before freeze**, including smoke tests (use synthetic data).

## 15. Freeze

### 15.1 Checklist (all must hold; the system refuses the final run otherwise)
1. Final dataset: 15 contracts + 15 BoQ, covering at least 3 projects and at least 2 templates, each with 6 verified condition texts and passing invariants; provenance fields complete (URL, date obtained, reuse terms); zero source overlap with pilot.
2. Gold locked: every gold unit `agreed` / `adjudicated` / `excluded` (with reason); a supporting span recorded for every gold value; reviewer construction-experience criterion met (section 7); agreement report generated before adjudication.
3. Pilot run `completed` on a config in the derivation chain; deviations log updated.
4. Hosted: `dataset.hosted_use_permitted` and `config.hosted_opt_in` true; owner approval if projected spend crosses the $3 gate.
5. Model availability confirmed; Ollama digest recorded; output mode frozen in the config (section 12).
6. Ethics checklist (section 17) complete before any real document is sent anywhere: consent recorded for each reviewer, provider retention and training settings verified and recorded, sanitisation done. Checked by a human (not enforced by the system).

### 15.2 Hash inputs (SHA-256 over a canonical JSON manifest)
Output JSON schema; glossary (all entries); normaliser code + unit/legal-form lexicons; scoring code (file hashes + git commit); prompt template text (exact bytes) per doc type; ANALYSIS_PLAN.md (file hash); model provider, id, snapshot/digest, quantisation; all parameters (temperature, top_p, max_tokens, num_ctx, output mode, thinking flag, retry policy); the three seeds; dataset manifest (sample ids, condition text hashes, construction methods); gold set hash (resolved canonical values + exclusions); call plan hash (ordered list of call keys); software versions (Python, library versions, Ollama version). The manifest (hashes only, no document text) is committed to git and e-mailed to the supervisor before the final run as a timestamped pre-registration (D26).

### 15.3 After freeze
No edits; any change requires a new derived config and a new run, and both are reported. Deviations (e.g. provider outage forcing a resume) go to a dated deviations log reported in the thesis. Exactly one final run per frozen config is analysed (D24).

## 16. Threats to validity

| Threat | Type | Mitigation / disclosure |
|---|---|---|
| Translation artefacts in KZ (and therefore MIXED) | construct, internal | prefer bilingual originals; human translation/post-edit; never the tested model; sensitivity analysis on bilingual-original items |
| Small n (15 per doc type) | statistical conclusion | paired design; effects reported with CIs, not significance alone; percentile bootstrap may under-cover at n = 15 — stated; null results described as "not detected", not "no effect" |
| Training-data contamination (public goszakup templates) | internal | anonymised names/values; values differ per document; VARIANT texts are novel; memorisation would tend to favour STANDARD and is discussed as an alternative explanation of H1 |
| Glossary validity (are variants real and equivalent?) | construct | attestation required; two-annotator equivalence check; illegitimate pairs excluded; glossary published |
| Researcher degrees of freedom in substitution | internal | "all concepts, all occurrences, one variant" rule; script-proposed spans; logged |
| Single model per experiment, two models total | external | no claims about model families or "LLMs in general" |
| Grounding heuristic for `hallucinated` | measurement | deterministic, described; total error is unaffected (categories only split failures) |
| Prompt in English | external | identical across conditions so it cannot explain within-model contrasts; RU/KZ prompts are future work |
| MIXED rule is artificial | external | formal and documented; per-segment-language breakdown exploratory |
| Annotator = author (if needed) | internal | disclosed; blind to outputs; third-person adjudication |
| Excerpts vs full documents | external | results apply to excerpts ≤ cap; long-context effects out of scope |
| `description` gold differs across conditions | measurement, construct | the BoQ primary macro includes it (A6); its paired difference mixes model behaviour with the change of gold text; 5-field description-excluded macro reported as pre-specified sensitivity analysis; per-field `description` contrast shown separately |
| Primary family is within-language only | statistical conclusion | between-language differences (C2, C3) are descriptive; a language effect on terminology sensitivity is exploratory (X1, X2) |

## 17. Ethics, provenance, licensing

### 17.1 Provenance and permission
- Only documents whose access and reuse terms permit research use enter the dataset. Documents with unclear or prohibiting terms are excluded.
- Each item records origin (public / permission-granted / synthetic), source URL or reference, date obtained, reuse terms (licence/reuse note), file SHA-256, who anonymised, who verified the text and when. Items without a recorded basis are excluded (BP-10 F1).
- No non-synthetic document text in git; only manifests and hashes. The published dataset (if any) contains only items whose terms allow redistribution; otherwise only hashes and procedures.

### 17.2 Sanitisation and hosted providers
- **Before any API submission**, personal identifiers (person names, IIN, phone numbers, e-mail, bank details), signatures, contact details and confidential commercial information are removed or replaced with placeholders as in section 4.2. Target values are not removed (section 4.2); a document whose target values are confidential under its terms is excluded.
- Only sanitised text is sent to a hosted provider. Before the first hosted call the provider's data-retention and model-training settings are verified and recorded in the config. Hosted calls also require owner approval (human gate).

### 17.3 Reviewers
- Reviewers give **informed consent** before participating. The consent states the purpose, what annotation involves, that annotators see no personal data, and their right to withdraw.
- **Withdrawal** is possible at any time before the reviewer's labels are anonymised; withdrawn labels are removed from the working data.
- Only the personal details needed for the study are collected (for example, language and construction-document experience as needed to check section 7, and a name for credit only if the reviewer agrees).
- Annotators participate voluntarily, are credited if they agree, and see no personal data.

### 17.4 Storage and retention
- Identifiable working data is kept in **encrypted, access-controlled storage**.
- The **re-identification key** (linking anonymised identifiers to source persons or documents) is stored **separately** from the data, under its own access control.
- Identifiable working data and the re-identification key are **deleted within six months of assessment**.
- After that only anonymised data, code and aggregate results are retained.

## 18. Budget estimate

No prices are assumed here. Fill in from the provider pricing page at decision time: `p_in` = USD per 1M input tokens, `p_out` = USD per 1M output tokens.

Per call: `cost = (I × p_in + O × p_out) / 10⁶`, with I = prompt template + excerpt tokens, O = output tokens.
Run: `C = N × (Ī × p_in + Ō × p_out) / 10⁶ × (1 + r)`, r = retry/orphan overhead (assume 0.05).

Assumptions (to be replaced by pilot measurements): template ≈ 600 tokens; excerpt ≈ 1,000 (RU) to 2,500 (KZ; Kazakh tokenises less efficiently) → **Ī ≈ 2,500** (conservative); output ≈ 300 (contract) to 900 (BoQ, 10 lines) → **Ō ≈ 600**. Non-reasoning model assumed; hidden reasoning tokens would multiply O.

| Item | Calls N | Input tokens N·Ī | Output tokens N·Ō | Cost (USD) |
|---|---|---|---|---|
| Pilot, hosted | 90 | 0.225 M | 0.054 M | (0.225 p_in + 0.054 p_out) × 1.05 = fill in |
| Final E1, hosted | 540 | 1.350 M | 0.324 M | (1.350 p_in + 0.324 p_out) × 1.05 = fill in |
| Worst case: both experiments hosted | 1,080 | 2.700 M | 0.648 M | (2.700 p_in + 0.648 p_out) × 1.05 = fill in |
| **Total worst case (pilot + 2 × 540)** | **1,170** | **2.925 M** | **0.702 M** | **(2.925 p_in + 0.702 p_out) × 1.05** |
| E2 local (Qwen3) | 540 + 90 | — | — | 0 API cost; wall-clock measured in pilot |

Feasibility check (no price assumed): the worst case stays within an allocation X if `2.925 p_in + 0.702 p_out ≤ X / 1.05`. The research share of the $20 total budget must leave room for product/assistant use; the pilot must also satisfy the $3 cumulative gate. After the pilot, the estimate is recomputed from measured tokens (`llm_call_ledger`) and the final hosted run starts only with owner approval.

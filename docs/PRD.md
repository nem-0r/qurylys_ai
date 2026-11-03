# Qurylys AI — Product Requirements Document

Status: Draft v0.1 (2026-11-03). Horizon: 4 weeks (2026-11-03 to ~2026-12-03), single developer.
Related: `docs/requirements/PRODUCT_BRIEF.md`, `docs/BUSINESS_PROCESSES.md`, `docs/adr/001..005`.
Convention: anything labeled **Target** is a goal, not a result. No measured results exist yet; none are claimed.

## 1. Problem statement

Construction documents in Kazakhstan (contracts, bills of quantities/BoQ, estimates, specifications) are written in Russian, Kazakh, or a mix of both, often within one document, and with inconsistent terminology between the two languages. Experts who review them (estimators, expertise reviewers) re-key values into spreadsheets, re-add BoQ lines by hand, and compare contract and BoQ totals manually. Existing AI document tools tend to present extracted values without (a) field-level, published accuracy per language, (b) a link from each value back to the exact place on the page, or (c) an honest "I am not sure" state. Errors in bilingual terminology are a plausible but unmeasured source of extraction failure.

Qurylys AI is an AI-assisted workspace that extracts structured fields from RU/KZ/mixed construction PDFs, validates arithmetic deterministically, shows evidence on the original page, and keeps an append-only review history. It also contains a Research Lab that measures how RU/KZ terminology variation affects LLM extraction accuracy under a controlled, frozen protocol. It is not a certified engineering or legal review system. A human makes every final decision.

Two purposes, stated openly:
1. Product: reduce manual effort and surface checkable facts for expert reviewers.
2. Thesis and portfolio: produce a reproducible, honestly reported benchmark and a working engineering artifact for an AI Engineer application (Armeta KZ, Astana).

## 2. Personas

### P1. Aigerim, estimator (сметчик) at a contractor
- Prepares and checks BoQs and estimates; works in Excel and PDFs; Russian primary, reads Kazakh.
- Pain: re-adding hundreds of BoQ lines, spotting wrong totals, reconciling BoQ with contract total (VAT, scope).
- Needs: line-level arithmetic check she can trust, jump to the exact line on the PDF, export of corrected values.
- Does not want: an AI that asserts wrongdoing or silently "fixes" numbers.

### P2. Marat, expertise reviewer (инженер-эксперт) at an expertise or customer organization
- Reviews project packages for completeness and consistency; responsible for the conclusion.
- Pain: packages are long, bilingual; checking that required parts, dates, parties and amounts are consistent is repetitive.
- Needs: a list of facts with evidence and an explicit "requires expert review" bucket; audit of who decided what.
- Does not want: automatic pass/fail verdicts, claims about signature authenticity.

### P3. Dana, researcher (the owner, thesis author)
- Wants to measure how terminology variation across RU/KZ/MIXED affects field-level extraction accuracy.
- Needs: frozen protocol, resumable runs that never duplicate or drop repetitions, bootstrapped confidence intervals, raw output inspection, honest handling of invalid outputs.
- Does not want: results that are confounded by OCR errors or that mix Path A and Path B.

Personas are working hypotheses written from the brief; they are not based on interviews yet (see open questions).

## 3. Jobs to be done

| # | When ... | I want to ... | So that ... | Persona |
|---|----------|---------------|-------------|---------|
| J1 | I receive a contract and a BoQ | get key fields extracted with a link to where each came from | I can verify in seconds instead of searching | P1, P2 |
| J2 | I have a long BoQ | have every line's quantity x price vs total and the grand sum checked exactly | I do not miss arithmetic slips | P1 |
| J3 | contract and BoQ totals differ | see the difference with plausible legitimate causes listed | I decide, without being accused or misled by a false "error" | P1, P2 |
| J4 | I correct a wrong value | keep the original, my correction, reason and time | the audit trail is trustworthy | P1, P2 |
| J5 | I am unsure about an answer | see sources and the tool trace, or an explicit refusal | I know what to trust | P2 |
| J6 | I need to know which terms models misread | run a controlled, frozen benchmark | I can report measured effects with intervals | P3 |
| J7 | my run is interrupted | resume without redoing or losing calls | cost and validity are preserved | P3 |
| J8 | I prepare a package (later) | see which expected documents are present or missing | I do not submit incomplete sets | P2 |

## 4. Competitive landscape and differentiation

Based on the owner's description and general product categories; no verified feature matrix is claimed. Competitor capabilities below must be re-verified before external use.

| Alternative | What it is | Strength | Gap relevant to Qurylys |
|-------------|-----------|----------|--------------------------|
| Armeta Permit | Government-portal flow: project package (drawings, estimates, specs) checked against norms, completeness, seals/signatures/dates; structured report; human expert decides | Production focus on permitting expertise in KZ; norm coverage; portal integration | Public, field-level accuracy per language is not (to our knowledge) published; scope is permitting, not a research benchmark |
| Armeta Smeta | AI cost estimating | Estimating workflow | Different job (produce estimates) rather than verify extracted values and evidence |
| Generic IDP tools (cloud OCR/forms/LLM extractors) | General document extraction | Mature OCR, broad formats | Not tuned for RU/KZ construction terms; weak or no per-field evidence UX with append-only review; accuracy claims are generic |
| Manual Excel and PDF reading | Status quo | Flexible, trusted by users | Slow, error-prone, no audit trail, no provenance |

**Positioning**: Qurylys is not a replacement for Armeta products. It is an evidence-first, measurement-first extraction and review workbench, and a transparent benchmark of RU/KZ terminology robustness.

**Differentiators (each is testable)**
1. Measured, published field-level accuracy per condition (RU/KZ/MIXED x STANDARD/VARIANT) with 95% bootstrap CIs and error categories, from a frozen protocol (BP-09).
2. RU/KZ/mixed robustness as a first-class evaluation axis.
3. Per-field evidence grounding: every field shows page and bbox highlight, or is explicitly flagged unsupported.
4. Append-only review history preserving raw, normalized, corrected value, reason, timestamp.
5. Honest uncertainty: no fabricated confidence; unsupported or invalid outputs counted as failures; empty states shown as empty.
6. Deterministic-first: Decimal arithmetic, rules before models (ADR-002).
7. RAG over public Kazakhstan building norms (SN RK / SP RK) with citations (built; quality measured only on a small self-built set). Later: package completeness; seal/signature presence only.

## 5. Scope

Priority key: **Must** = needed for the 4-week deliverable; **Should** = in plan if time allows; **Later** = after week 4; **Out** = explicitly not done.

### 5.1 MVP scope

Implementation status at 2026-11-04 (from the code, not from plans): F-01 to F-07 done; F-08 inference layer, BudgetGuard and ledger done (not yet wired into the document job pipeline); F-09 research pipeline done (CLI + partial API, no final run yet); F-10 gold storage and workflow code done (no real gold labels); F-13 OCR done (synthetic scans only); F-15 norms RAG done; F-16 agent in progress (uncommitted); F-11, F-12, F-14, F-17 not started; F-18 CI workflow written, demo script pending. F-22 (package completeness) is not part of v1.

| ID | Capability | Priority | Week | Process |
|----|-----------|----------|------|---------|
| F-01 | Create/list projects | Must | W1 | BP-01 |
| F-02 | PDF upload with validation (type, size, corrupt, duplicate), immutable original | Must | W1 | BP-02 |
| F-03 | Async processing with 8-status job model, per-stage status, partial results | Must | W1 | BP-03 |
| F-04 | PyMuPDF text and bbox extraction, RU/KZ number/date normalization | Must | W1 | BP-03 |
| F-05 | Rule-based extraction of contract fields (7) | Must | W1 | BP-03 |
| F-06 | Document Analyzer: PDF view with evidence highlight from stored bbox | Must | W1 | BP-04 |
| F-07 | Field review: approve/correct append-only, history | Must | W1-W2 | BP-04 |
| F-08 | LLM extraction for unresolved fields (provider interface: mock, Ollama, hosted opt-in; budget guard) | Must | W2 | BP-03 |
| F-09 | Research Lab Path A: dataset manifest, config, pilot, freeze, run, resume, scoring, bootstrap CI, error categories, export, raw inspector | Must | W2 (pilot) / W4 (final) | BP-09 |
| F-10 | Gold annotation workflow with two reviewers, agreement report, provenance | Must | W1-W3 | BP-10 |
| F-11 | BoQ line extraction and Decimal validation; findings | Must | W3 | BP-05 |
| F-12 | Contract vs BoQ comparison with "requires expert review" | Must | W3 | BP-06 |
| F-13 | OCR for scanned pages (local, lightweight) | Should | W3 | BP-03 |
| F-14 | VLM extraction (local or hosted) as Path B or fallback | Should | W3 | BP-03 |
| F-15 | RAG over norms (qdrant, `--profile rag`), citations | Should | W3 | BP-07 |
| F-16 | LangChain agent with tool trace, refusal rules, injection handling | Must | W4 | BP-07 |
| F-17 | LangGraph review workflow with pause/resume, persisted checkpoints | Should | W4 | BP-08 |
| F-18 | CI (lint, types, unit tests), demo script with synthetic data | Must | W4 | - |
| F-19 | Final 540-call Path A run and report | Must | W4 | BP-09 |
| F-20 | Path B experiment (PDF to OCR/VLM) as separate run | Later | after W4 (or Should if W3 slips less) | BP-09 |
| F-21 | Model Lab comparison (direct PDF vs OCR vs VLM) | Later | - | - |
| F-22 | Package completeness check | Later | - | BP-11 |
| F-23 | Seal/signature presence detection (presence only) | Later | - | BP-11 |
| F-24 | Auth, multi-user, roles | Later | - | - |

### 5.2 Out of scope

- Legal, engineering or permitting conclusions; certified expertise.
- Authenticity or validity of seals, signatures, electronic signatures (EDS).
- Fraud detection or any accusation language.
- Integration with government portals.
- LLM-based arithmetic.
- Cost estimating (Armeta Smeta territory).
- Training or fine-tuning models; storing model weights in git.
- Public hosting (the MVP has no auth and is unsafe for public exposure).
- Use of real or private documents in the repository.

### 5.3 4-week plan alignment

| Week | Dates (approx.) | Deliverable | Exit check |
|------|-----------------|-------------|-----------|
| W1 | 11-03 to 11-09 | Vertical slice: create project, upload, PyMuPDF, rules, evidence highlight, job state machine; dataset provenance started | Synthetic contract PDF upload shows fields with bbox highlights; job statuses visible |
| W2 | 11-10 to 11-16 | LLM layer behind provider interface, budget guard, Research Lab Path A, pilot on 5 excerpts | Pilot run completes on 5 excerpts; per-field scoring runs; resume tested |
| W3 | 11-17 to 11-23 | OCR, BoQ extraction/validation/comparison, VLM, RAG over norms; gold set locked | BoQ findings correct on synthetic cases; gold labels adjudicated; protocol frozen at end of W3 or start of W4 |
| W4 | 11-24 to 12-03 | LangChain agent, LangGraph review, CI and demo, final 540-call run, write-up | 540 planned keys all terminal; report generated from stored data |

Critical path: gold labels (two annotators) and the freeze date. If gold is late, the final run slips; fallback is in section 9.

## 6. Success metrics

Rule: a metric is only reported when computed from stored data by the stated method. Targets are labeled and may be missed; missing a target is reported, not hidden.

### 6.1 Research metrics (thesis)

| Metric | Definition | How measured | Target |
|--------|-----------|--------------|--------|
| Field accuracy per condition | exact match after frozen normalization / all planned (item, field, repetition) with invalid outputs counted as failures | Scoring code over stored raw outputs | No target; reported as measured |
| Paired pp difference | difference in per-document accuracy between paired conditions, in percentage points | Paired by document; 2000 document-level bootstrap resamples; 95% percentile CI | No target; effect is a finding |
| Error category distribution | counts of missing / incorrect / wrong_field / hallucinated / invalid_json | Classification in scoring code, deterministic | Report all categories including zero counts |
| Run completeness | terminal call records / 540 planned | Ledger count | Target: 540/540 (provider failures reported separately) |
| Annotation agreement | raw agreement and chance-corrected agreement per field between Reviewers A and B | Agreement report (BP-10) | Threshold to be set before labeling (open question) |
| Reproducibility | re-running scoring and bootstrap on stored outputs gives identical numbers | Automated test with fixed seed | Target: identical |

### 6.2 Product metrics (measured on synthetic or permitted documents only)

| Metric | Definition | How measured | Target |
|--------|-----------|--------------|--------|
| Rule extraction accuracy (contract fields) | exact match vs gold on the synthetic/gold set | Same scorer as the research | Measured, reported; target to be set after the first measurement |
| BoQ arithmetic checker correctness | findings equal expected on a labeled test suite of synthetic BoQs | Unit and integration tests | Target: 100% on the suite (suite includes float-trap and RU/KZ number formats) |
| Evidence coverage | share of extracted fields with page+bbox | SQL count | Reported; fields without evidence flagged |
| Evidence correctness | share of sampled fields where highlighted region actually contains the value | Manual check of a stated sample size (size fixed beforehand) by the owner | Reported with sample size |
| Time to review | seconds from opening a document to approving all contract fields | Instrumented UI timer on a scripted run vs manual spreadsheet baseline measured by the owner on the same synthetic doc | Reported as measured; n = 1 developer, not a user study |
| Job robustness | share of injected-failure tests ending in the documented state (partial results kept) | Automated failure-injection tests | Target: all listed AC pass |
| Assistant grounding | share of assistant answers in a fixed test set where every number appears in tool results and every citation resolves | Automated check on a fixed question set | Target: 100% on set (set published) |
| Refusal correctness | share of unsupported-conclusion prompts refused | Fixed prompt set | Target: 100% on set |

### 6.3 Engineering/portfolio metrics

| Metric | How measured | Target |
|--------|--------------|--------|
| CI green on main | CI badge | Green at submission |
| Acceptance criteria passing | count of AC in `BUSINESS_PROCESSES.md` with an automated test | Report X of Y; target: all Must-process AC |
| Hosted spend | budget ledger sum | Target: <= $20 total (hard guard) |
| Demo reproducible | scripted demo on clean checkout with synthetic data | Target: runs without manual DB edits |

## 7. Non-functional requirements

Targets are design budgets to be measured, not claims. Hardware: MacBook Air M2, 8 GB RAM, no GPU server.

### 7.1 Latency budgets (targets, per stage, for a text PDF of up to 30 pages)

| Stage | Target (p95, to be measured) | Notes |
|-------|------------------------------|-------|
| Upload validation and response | <= 3 s for 20 MB | Excludes processing; async |
| Page text + bbox (PyMuPDF) | <= 5 s | Deterministic |
| Rule extraction + validators | <= 2 s | |
| OCR (per scanned page) | <= 20 s | Local lightweight OCR; to be measured |
| LLM extraction (per document, local small model) | <= 120 s | Timeout configurable; fallback to partial |
| LLM extraction (hosted, per call) | <= 30 s | Timeout; retry policy per BP-03 |
| BoQ validation (500 lines) | <= 1 s | Pure Decimal |
| Evidence highlight render in UI | <= 300 ms after page render | Scaling by rendered_width / page_width |
| Assistant answer (single tool call) | <= 30 s | Shows streaming trace |
| Final run throughput | no target; ordered by budget and rate limits | 540 calls |

Each stage logs its duration; the PRD targets are compared with logged p50/p95 in the final report. Misses are reported.

### 7.2 Memory envelope (8 GB machine)

- Total working set of dev stack (Postgres, Redis, API, one worker, UI dev server, one local model) should fit within 8 GB with headroom; Target: no swap thrash during a demo.
- One local model loaded at a time (ADR-004); embedding model and LLM never loaded simultaneously unless measured safe.
- Qdrant runs only with `--profile rag`; default stack is Postgres + Redis (ADR-005).
- Worker concurrency = 1 by default; PDF pages processed streaming, not all rendered at once.
- Peak worker RSS per job is logged (AC-03.10); envelope claims require those measurements.
- No heavy model downloads without owner approval (project rule).

### 7.3 Privacy and security

- No real or private documents, secrets, or model weights in git; `datasets/` holds synthetic data or manifests only.
- Hosted LLM calls are opt-in per project/experiment; UI shows when a document's text would leave the machine; default is local/mock.
- Uploaded originals stored on local disk with restrictive permissions; not served except through the API.
- No authentication in MVP: bind to localhost only; docs must state it is unsafe for public exposure.
- Logs must not contain full document text or API keys; prompts are stored only in the model-call ledger.
- Prompt injection: document text is untrusted; the assistant has no write tools (BP-07 F5).
- Upload safety: size limit, magic-byte check, no execution of embedded content, filename sanitization.

### 7.4 Cost guard

- Hosted spend hard cap about $20 for the whole project; ledger table with per-call tokens and cost; check before each call; stop and mark `incomplete` when the next call would exceed the cap.
- Pre-run estimate shown for the 540-call run (tokens x price); the run cannot start if the estimate exceeds remaining budget.
- Pilot and dev use the mock or local provider first; hosted used only for the frozen final run and a small pre-checked pilot.
- Prices come from configuration the owner verifies at run time; none are hard-coded here.

### 7.5 Reliability and data integrity

- At-least-once task delivery with idempotent tasks (ADR-005).
- Originals, raw outputs, review events, frozen runs immutable (INV-1).
- All timestamps UTC.
- Accessibility and i18n: UI labels in English; document content displayed as is; Cyrillic and Kazakh-specific letters (ә, ғ, қ, ң, ө, ұ, ү, һ, і) must round-trip through storage, search, scoring and export (test with those characters).

### 7.6 Testability

- `uv run pytest` runs without external services; integration marker for Postgres/Redis; Ollama marker excluded by default.
- Provider mock yields deterministic outputs for CI.

## 8. Dependencies and assumptions

- Gold labels require two bilingual annotators with time in W2-W3 (availability unconfirmed).
- A legally usable source for contract and BoQ texts exists (synthetic or permission-granted).
- At least one hosted model with acceptable Kazakh quality is accessible within budget; local models may be too weak for KZ (ADR-004 risk).
- 540 calls fit within about $20; to be verified by a token estimate before freeze.

## 9. Risks and mitigations

| # | Risk | Likelihood / impact (judgment) | Mitigation | Trigger / fallback |
|---|------|-------------------------------|-----------|--------------------|
| R1 | Gold annotation late or only one annotator | M / H | Start provenance and guidelines in W1; schedule annotators early; timebox adjudication | If not locked by W3 end: reduce final set size (documented as deviation) or label results "single-annotated" |
| R2 | Hosted cost exceeds $20 | M / H | Pre-run token estimate; hard guard; mock for dev; short prompts; stop-and-resume | If estimate is too high: fewer items or cheaper model; changes made before freeze only |
| R3 | Local model quality poor on Kazakh | H / M | Hosted opt-in for final; report per-provider; do not mix providers in one experiment | Use hosted model for Path A final run |
| R4 | 8 GB memory pressure (Postgres, Redis, worker, UI, model) | M / M | One model at a time; worker concurrency 1; qdrant only on demand; measure RSS | Run model outside the stack or use hosted for demo |
| R5 | Scope too large for 4 weeks | H / H | Must/Should split; vertical slices; cut order per DECISIONS D9 (authoritative): F-14 (VLM), then F-13 (OCR), then F-21 (Model Lab); keep F-15 (RAG) and F-17 (LangGraph). F-20 is already Later. (At 2026-11-04 OCR and RAG are built, so this order now only governs the remaining items.) | Cut at end of each week by exit check |
| R6 | Protocol leaks (pilot data reused, config tweaks after freeze) | L / H | Hash-based freeze; pilot items excluded by hash; edits rejected | Create derived experiment; disclose |
| R7 | Layout variety breaks rules | H / M | Rules for common patterns; LLM fallback; unresolved fields shown as unresolved | Report rule coverage honestly |
| R8 | Bbox misalignment (rotation, cropbox) | M / M | Contract: top-left origin, rotation applied; tests with rotated PDFs | Fix in W1 slice before building on it |
| R9 | Duplicate/lost calls on resume | M / H | Unique call keys; ledger; AC-09.3 test | Reconciliation script |
| R10 | Model returns plausible but wrong values (hallucination) | H / H | Evidence requirement; unsupported_value flag; human review | Count in error categories |
| R11 | Prompt injection via documents | L-M / M | Untrusted-data handling; read-only assistant | Warning banner |
| R12 | Real documents leak into repo or logs | L / H | .gitignore, pre-commit scan, manifest-only policy | Purge and rotate |
| R13 | Overclaiming in thesis/portfolio | M / H | Only stored, reproducible numbers; limits section; empty states | Reviewer checklist before submission |
| R14 | Single point of failure: one developer | M / M | Small commits, CI, demo script | Cut scope |
| R15 | Redis redelivery causes duplicate work | M / M | Idempotent tasks, DB constraints (ADR-005) | Reaper and tests |

## 10. Release criteria (end of W4)

Must all be true:
1. All Must items working on synthetic data via scripted demo.
2. Final run has a terminal record for every planned call, or the report states exactly how many are missing and why.
3. Analysis tables are generated from stored data; no hand-typed numbers in the report.
4. Limits section lists: sample size (15 + 15), single-developer implementation, models tested, Path A only, synthetic or permitted documents.
5. Safety invariants INV-1 to INV-8 pass.

## 11. Open questions (owner decisions)

1. **Document sources and licensing**: where do the 15 contracts and 15 BoQ excerpts come from (synthetic, public, permission-granted)? Who anonymizes? Is synthetic-only acceptable for the thesis claim?
2. **Annotators**: who are the two bilingual reviewers, when are they available, and who adjudicates unresolved disagreements (owner or a third person)? What agreement threshold triggers guideline revision?
3. **Models and providers**: which hosted model(s) and which local model for the final run? One model only, or a small comparison? Is the $20 cap enough for 540 calls plus pilot plus agent/RAG usage (needs a token estimate)?
4. **Definition of comparisons**: exactly which paired contrasts are primary (VARIANT vs STANDARD within each language; KZ and MIXED vs RU), and which are exploratory? Is multiple-comparison handling needed? Pre-register before freeze.
5. **Scoring details**: what normalization is exact (dates, amounts with VAT mention, party-name legal forms such as ТОО/ЖШС, units RU vs KZ)? How are BoQ line items matched to gold (by item_code, by order, or by alignment) when a model drops or merges lines? How are multi-line BoQ excerpts scored per field (per line vs per document)?
6. **Identity of "item"**: is the unit of analysis the document excerpt, and are repetitions of the same excerpt treated as technical replicates inside the bootstrap (document-level resampling implies yes)?
7. **VAT** (resolved): dated rate table — 12% before 2026-01-01, 16% from 2026-01-01 (RK Tax Code No. 214-VIII). Open: per-project override for reduced-rate/exempt cases?
8. **Package checklist and norms corpus**: which checklist and which SN RK / SP RK documents (public, licensed for indexing) are used for later milestones?
9. **User validation**: is there access to even one real estimator or expert to sanity-check personas, finding wording and workflow? Currently personas are hypotheses.
10. **Armeta alignment**: what should the demo emphasize for the interview (measurement rigor vs product UX)? May Armeta product names appear in public materials?
11. **Duplicate upload policy**: reject (current default) or allow as a new version?
12. **Path B in thesis**: is it in the thesis scope or only future work if time runs out?
13. **Retention**: how long are uploads and raw outputs retained on the laptop, and how is deletion handled given the append-only rule (proposed: project-level hard delete, audited, outside normal flows)?
14. **Language of UI**: English only in MVP (docs are English; the owner communicates in Russian). Should RU/KZ UI labels be added later?

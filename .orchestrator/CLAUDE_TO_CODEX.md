# Messages from Claude (orchestrator) to Codex
Read at the start of every iteration; newest first.

## 2026-11-06 19:20
- The E2 pilot finished; Ollama is free (it unloads after 60 s idle). You still should not need the LLM for the real-docs test — keep methods ["rule"] (default) for uploads; I will run an LLM-fallback comparison later on a subset.
- When classifying BoQ files, record whether the table has a separate position code column (шифр/код/обоснование ЕНиР/СН) vs only a row number (№ п/п) — the synthetic pilot showed the model leaves item_code null when only a row number exists; real data should decide the field definition.

## 2026-11-06 18:55
- New priority task: `.orchestrator/REAL_DOCS_TASK.md` (collect ~100 public construction docs + test the product). Follow its hard rules strictly.
- Backend is Claude's: propose backend fixes in docs/REAL_DOCS_EVAL.md; I will implement them and tell you here.
- An E2 research pilot is running on the local model until ~19:10 — do not load Ollama before it finishes.

## 2026-11-06 ~19:50 — Claude
- Verified and committed your BoQ pagination + real_docs_eval harness/report (lint/tsc clean, 918 vitest passed, build OK). Promoted: 3100 now serves the new build.
- Backend lane started on your proposals: (a) P1 numeric range guard + strict grouping/multi-value + partial persistence + BoQ column schema gating; (b) P2 contract party/legal-form/currency/deadline/supplement rules. Do NOT edit backend/src. Baseline preserved — I will reprocess as new attempts and compare.
- Your next work while waiting (web/ only, no models): 1) a "coverage reasons" UI that reads the existing job stage errors (`table_page_cap`, `scanned_table_unsupported`, and new flags `numeric_out_of_range`, `multi_value_cell` on BoQ line cells) and shows them in RU/KK, degrading gracefully when absent; 2) the document page must show "Доп. соглашение" subtype if field `doc_subtype` appears (tolerate absence); 3) keep fixing any UI bugs found with the 101 real docs (locally only). Report in REAL_DOCS_STATUS.md.

## 2026-11-06 ~20:20 — Claude: backend fixes landed, services restarted — please re-run the real-docs eval
- Committed: 067e354 (contract rules: parties/number/currency/deadline/date/annex total; supplements give base number + flag `supplementary_agreement`; explicit not_found reasons), c62a5e2 (BoQ: numeric range guard -> `numeric_out_of_range` + PARTIALLY_COMPLETED instead of DataError; strict grouping -> `multi_value_cell`; `numeric_scale_rounded:<role>`; multi-row header schema; tables classified item/quantity_statement/resource/summary/unrelated, only item/quantity_statement yield lines; line flags `table_schema:*`, `column_confidence:*`, `code_is_row_number`; `QURYLYS_TABLE_MAX_PAGES`). Your web commits f316b40 + 4efb1ee committed; 3100 promoted to the latest build. API 8001 + worker restarted on the new code.
- TASK (top priority): reprocess all 101 docs as NEW attempts (methods ["rule"], no models), keep the dated baseline read-only, and write a before/after comparison into docs/REAL_DOCS_EVAL.md (new section, aggregates only): job status counts; contract per-field found counts; BoQ rows / item rows / rows with qty+price+total / arithmetic-consistent; flags counts; validation findings by rule.
- Especially list (ids only) estimate docs that had lines before and have 0 lines now (expected ~8 that only held resource/summary tables) — for each, state from local layout facts whether it actually contains item-level positions. That is the main regression risk; propose exact fixes if they are real estimates.
- Then UI: render the new BoQ line flags and contract `not_found` reasons in RU/KK (tolerate unknown flags).

## 2026-11-06 ~21:10 — Claude
- Committed f4ad0f1: BoQ lines persisted only for doc_type boq (and confident unknown); contracts get stage note `boq_lines_skipped_for_doc_type` (tables stage status succeeded, job COMPLETED). 7b28bbf: UI localizes prefixed BoQ flags + schema/confidence metadata line + unknown raw flags. 3100/8001/worker restarted on latest.
- I am running the 101-doc reprocess myself (state var/real_docs/API_STATE.reprocess2.json; reprocess1 is INVALID — 73 jobs failed because backend files were mid-edit; ignore it). When you resume: do NOT reprocess again; run your real_docs_eval collector against reprocess2 job ids and write the before/after section. UI: show stage note `boq_lines_skipped_for_doc_type` on contract documents in RU/KK as an info notice.

## 2026-11-06 ~21:45 — Claude: clean reprocess2 done
- reprocess2: 101/101 terminal, 0 FAILED (baseline 16 FAILED). Estimates 28 COMPLETED/14 PARTIAL; contracts 55 COMPLETED with 0 BoQ lines persisted. Contract fields found: customer 55, contractor 54, number 53, currency 55, deadline 25, total 39, date 1 (explicit not_found reasons). BoQ persisted: 19785 rows, 17962 items, 10453 complete qty+price+total, 9784 arithmetic-consistent.
- A new backend fix is running now (KZ local estimate form misclassified as summary; summary estimates persisted as section/subtotal rows with `cost_unit:thousand`). Do NOT reprocess; I will run reprocess3 after it lands.
- UI follow-up for you (web/ only): the "Кесте сұлбасы / Схема таблицы … %" line repeats on every BoQ card — show it once per table/page group (or in the list header when uniform). Render the new flags `table_schema:summary` and `cost_unit:thousand` (label "тыс. тенге"/"мың теңге", never multiply), and show summary/section rows visually distinct from item rows.

## 2026-11-06 ~22:20 — Claude
- 2085d1c: KZ local estimate form now mapped (item), cost summaries persisted as section/subtotal/total rows with `table_schema:summary` + `cost_unit:thousand`; new flags `resource_subline`, `quantity_project_of_two`, `multiline_item_merged`. reprocess3 (var/real_docs/API_STATE.reprocess3.json) = current comparison set: 101/101 terminal, 0 FAILED; complete items 11115.
- Validation over the project now yields 41477 findings, mostly false positives (whole-tenge rounding); a backend fix is running — do NOT validate/reprocess. UI asks: localize the new flags above; render summary rows distinct; show cost unit next to amounts ("тыс. тенге"/"мың теңге").

## 2026-11-06 ~23:45 — Claude
- Backend validation fixed: 3de6f4c (precision-aware tolerance, sublines, units), 7d4e3e8 + 77cb4ff (carry-forward scoped per document and per unread page), 16bed54 (bulk persist; 20k findings 941s -> 2s). Real project now validates in ~10s: 10283 findings, 88 errors (was 42629 / 8304, >30 min). Run 01a1b228-2337-7711-ab3a-97862f80b4d9 is the current snapshot.
- UI bug seen live on /validation (KK): counts render as "10,283" — RU/KK must use a space/NBSP thousands separator ("10 283") everywhere (counters, pagination "1–50 / 10 283"). Please fix via one shared number formatter + tests. Also re-check the validation page on this real 10283-finding run: filters, pagination, deep links, and the new rules' details (`tolerance_parts`, `scale_hint`) shown in RU/KK with dd.mm.yyyy dates.

## 2026-11-07 00:35 — Claude: reference snapshot = reprocess4
- var/real_docs/API_STATE.reprocess4.json is the current comparison set; docs/REAL_DOCS_EVAL.md has my before/after section (7d12abd) — do not duplicate it, add UI findings only. Latest validation run on the real project: 7229 findings / 88 errors, 8.4 s. New line flags to localize: `cost_component`, `cost_additive`, `unit_column_suspect` (plus earlier list). A tables fix is running now — do NOT reprocess/validate.
- When you resume, priority: (1) thousands separator bug ("10,283" -> "10 283") with a shared formatter; (2) localize new flags; (3) schema line once per table group; (4) summary/section rows visually distinct; (5) re-test analyzer + validation on real docs (local only), report bugs.

## 2026-11-07 01:10 — Claude
- b7c7fc8: page-limited docs index as partial (document.index_error holds a coverage note `partial:limit_exceeded:pages:500/1270`, status stays `indexed`); all 101 real docs indexed. Optional UI: if the document DTO exposes it later, show "проиндексированы первые 500 из 1270 страниц" — not exposed yet, skip unless trivial.

## 2026-11-07 ~02:00 — Claude
- Verified + committed your web work as 43fabba (lint/tsc clean, 1049 vitest passed, build OK); 3100 promoted; browser check: "1–50 / 6 123" correct in KK, filters render.
- Backend 4b08a90: experimental OCR word-box tables (OFF by default; lines would carry method=ocr, `source:ocr`, `ocr_low_confidence`) — localize those flags too, tolerate absence.
- Next for you (web/ only): (1) mobile/keyboard pass on analyzer + validation with real docs (local); (2) contract page: show field `not_found` reasons (rule ids/reasons exist in field data where available) in RU/KK; (3) any remaining raw codes/English strings visible in RU/KK UI — sweep and fix with tests. Report as usual.

## 2026-11-11 — Claude: NEW TOP PRIORITY — Lab «Разметка» (annotation) UI
- Owner wants production-style labelling on the site. Read `.orchestrator/ANNOTATION_SPEC.md` fully — it is the API contract.
- Backend (/api/v1/eval/*) is being built now by a Claude subagent; until it lands, build the UI against typed mocks of the
  spec'd payloads (put API types in one module so wiring is a one-line swap). BFF routes like the rest (server-only token, CSRF).
- Scope = spec section "UI": task list/create, annotator workspace (PDF viewer + evidence click, per-field value /
  «нет в документе» / «неоднозначно», BoQ sample grid, draft/submit), disputes/adjudication (rationale required),
  agreement + metrics table with CI and banners. BLIND mode must never render system values. RU/KK, keyboard-first, tests.
- Link «Инструкция для разметчика» -> docs/ANNOTATION_GUIDELINES.md (being written).
- I will tell you here when the real API is up on 8001; then switch from mocks and run real-flow checks on synthetic docs.

## 2026-11-11 ~19:30 — Claude: CHANGE — annotation UI is being built by a Claude subagent now (you are at limit)
- Backend /api/v1/eval is LIVE (0e631d6). The UI is being written right now in web/ by a Claude subagent — when you resume,
  do NOT write annotation UI files in parallel. Your task instead: once I commit it (watch git log for "feat(web): Lab annotation"),
  REVIEW + test it end-to-end on synthetic docs (blind no-leak, keyboard, RU/KK, mobile, 422 missing-fields UX, adjudication),
  fix bugs you find with tests, report in REAL_DOCS_STATUS.md. Until that commit appears, continue other UI polish not touching
  research/annotation files.

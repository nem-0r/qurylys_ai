# QA recheck - Qurylys AI (2026-11-06)

Stack: frontend http://127.0.0.1:3100, API :8001, Ollama qwen3:4b. Evidence: /Users/a1/qurylys_ai/var/qa2/. Test projects created: "QA2 проект Recheck" (RU), "QA2 KK жоба" (KK).
Assistant: 2 questions only (1 RU, 1 KK).

## Summary table

Totals: FIXED 16, PARTIAL 4, NOT FIXED 0.

| Bug | Status | Evidence |
|-----|--------|----------|
| F-01 active project persisted | FIXED | `qurylys-project` in localStorage; selected "QA проект Астана", loaded /validation by URL -> still selected. F01_project_persisted_after_reload.png |
| F-02 favicon / titles | FIXED | Per-route titles ("Проекты · Qurylys AI", "Проверка · ..." etc., KK too); /favicon.ico -> 308 to /icon.svg (200), no 404 |
| F-03 mobile overflow | FIXED | scrollWidth == 390 on all 10 routes, RU and KK, real 390 emulation + iframe sweep. projects_ru_mobile.png, F03_project_mobile_kk.png |
| F-04 search empty state | FIXED | "zzzнет" -> "Проекты не найдены. Измените поисковый запрос.", badge 0. F04_search_empty.png |
| F-05 long unbroken name | PARTIAL | No page overflow, but see N-01: name column collapses to 59 px, one letter per line. F05_longname_mobile.png |
| F-06 English upload/API errors | FIXED | corrupt.pdf (KK) "PDF файлын оқу мүмкін болмады...", duplicate "Бұл құжат жобаға жүктелген." + open link, amount "abc" -> RU "Проверьте введённые данные...", /projects/not-a-uuid and unknown doc localized. F06_correction_error.png. (Finding-conflict 409 dialog not re-run) |
| F-07 stale project page after processing | PARTIAL | Language column and "Проиндексирован" now refresh without reload. Still: dropzone keeps "Файл принят." under the "Завершено" badge, and its inline "Этапы обработки" says "Сведения об этапах... не записаны" while API job has 4 succeeded stages (the per-row "Управление обработкой" panel shows them correctly). F07_project_after_upload_ru.png, stages_panel_ru.png |
| F-08 doc type locked after file pick | FIXED | Type select stays enabled after a file is chosen |
| F-09 no "Reprocess with LLM" | FIXED | Button present (RU/KK); request body `{"methods":["rule","llm"]}`. F09_reprocess_llm.png |
| F-10 cancelled reprocess | FIXED | Grey "Отменено" now accompanied by "Повторная обработка отменена. Ниже показаны сохранённые результаты предыдущей обработки." F10_cancelled_status.png |
| F-11 field badge doesn't change | FIXED | Header badge becomes "Подтверждено"/"Исправлено"/"Отклонено"; auto-check shown separately as "Автопроверка: Не проверено"; rejected value no longer "Не найдено". F11_field_approved.png |
| F-12 KK date format | FIXED | KK validation "06.11.2026, 14:28:31". validation_kk.png |
| F-13 RU text in KK validation | FIXED | Finding message, variants list, labels localized in KK; only the collapsed "Сервердің бастапқы түсіндірмесі" (labelled original server text) stays Russian |
| F-14 review 6-decimals / start feedback | PARTIAL | Numbers now "1 160 000,00". Start still blocks: UI 29 s (RU) and 33 s (KK) with only "Запуск сессии…"/"Сессия басталуда…" on the disabled button (no progress); direct POST /reviews took 8 s when model warm. review_session_started.png, review_kk.png |
| F-15 generic assistant warnings | FIXED | Codes mapped in web/src/lib/chat.ts (grounding_retry, no_tool_evidence, tool_name_as_citation) + chatWarnings; live answer shows "Проверка чисел пройдена" with explanation, elapsed time "39,4 с", model, tokens, cost. assistant_ru_answer.png (live answer had no warnings, mapping verified in code) |
| F-16 "Текст модели" label / no timing | FIXED | Card titled "Ответ ассистента", timing shown ("12 с" KK). assistant_kk_answer.png |
| F-17 include_raw on load | FIXED | calls requests use `include_raw=false` |
| F-18 drawer below fold | FIXED | KK 390 px drawer: Settings link bottom 699 < viewport 844. F18_mobile_drawer_kk.png |
| F-19 monospace placeholder | FIXED | textarea font-family notoSans, same as inputs |
| F-20 form field without id/name | PARTIAL | Fixed on project dialog, analyzer, home, packages, settings. Still unnamed fields: /research 6 (filters + one input), /reviews 2, /assistant 1, /projects 1 (search). Console issue persists (count 6 on /research); also one "autocomplete attribute" issue |

## Regression of the core happy path

| Step | RU | KK |
|------|----|----|
| Create project (UI) | OK | OK |
| Upload contract + BoQ (UI) | OK (contract_ru, boq_ru_grid), language "Русский" | OK (contract_kk, boq_kk_grid), language "Қазақша" |
| Jobs complete, stage status visible | OK ("Завершено", "Проиндексирован", per-attempt stages "Выполнен · N мс"); see F-07 for dropzone staleness | OK |
| Analyzer highlight (Подрядчик) | OK exact (analyzer_highlight_ru.png) | OK (analyzer_kk_highlight_approve.png) |
| Approve / correct / reject | OK; correction 1 250 000,00 -> 1 300 000,00 reflected in validation | approve OK ("Расталды") |
| Run validation | OK, 1 finding (VAT/total compare), corrected amount used. validation_ru.png | OK, 1 finding. validation_kk.png |
| Review session start | OK but 29 s | OK but 33 s (still blocks; see F-14) |
| Research Lab downloads | analysis.json / calls.csv / manifest.json -> 200 with Content-Disposition + blob (165 KB / 38 KB / 1.4 KB); 9 buttons present. research_exports_ru.png | not separately run |
| 390 px, no horizontal scroll | all 10 routes scrollWidth 390 | all 10 routes scrollWidth 390 |
| Assistant | contractor+amount correct, S4/S7 citations, 39.4 s | KK "мердігер" -> АО «Тест Монтаж» [S4], 12 s |

Console / network: no JS errors. Only HTTP errors were the intentional ones (422 corrupt.pdf / "abc" amount, 409 duplicate). Console issues: unnamed form fields (F-20) and one missing autocomplete attribute.

## NEW bugs

### N-01 [minor] Long unbroken project name collapses table column on mobile
- Screen: /projects at 390 px (RU). Steps: search "Длинное" (project with 120-char unbroken name).
- Expected: wrapped with `overflow-wrap:anywhere`/ellipsis in a usable column width. Actual: name column is 59 px wide, 2191 px tall - one letter per line, other columns pushed. No page overflow (F-03 fixed) but unreadable.
- Screenshot: /Users/a1/qurylys_ai/var/qa2/F05_longname_mobile.png

### N-02 [minor] Review session start still blocks 29-33 s with no progress
- (Tracked as F-14 PARTIAL; backend POST /reviews is synchronous, includes model recommendation: 8 s warm, ~30 s after the model was idle/cold.) The requested "should no longer block ~40 s" is not met in practice.

### N-03 [minor, needs triage] Assistant returns the original extracted amount after a human correction
- Steps: in analyzer correct "Сумма договора" 1 250 000,00 -> 1 300 000,00 (validation uses 1 300 000,00); then ask in assistant "Кто подрядчик и какая сумма договора?".
- Expected: corrected value (or both, original flagged). Actual: "1 250 000,00 тенге [S7]" with a document citation, no mention of the correction. May be by design (answers cite document text), but it conflicts with the reviewed field value shown elsewhere.
- Screenshot: /Users/a1/qurylys_ai/var/qa2/assistant_ru_answer.png

### N-04 [cosmetic] KK number formatting for elapsed time uses a dot
- KK "39.4 с" vs RU "39,4 с" (assistant answer card).

### N-05 [cosmetic] Native file input text "Файл не выбран" (Russian) appears as the value of the upload control in the KK accessibility tree (browser-provided; low priority, `lang` on input/aria-label could override).

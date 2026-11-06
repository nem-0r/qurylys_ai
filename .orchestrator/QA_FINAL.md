# QA final - Qurylys AI (2026-11-06)

Stack: frontend :3100, API :8001. Demo project SYNTHETIC-DEMO-20261106T131319Z-358baec3412a; one temp QA project (long name, archived afterwards). Assistant/LLM not used. Evidence: /Users/a1/qurylys_ai/var/qa3/. Viewports: 1440 (resize) and 390 (emulate, mobile) in RU and KK.

Totals: FIXED 7 (N-04 code-verified only), PARTIAL 0, NOT FIXED 0. New bugs: 0 blocking; 2 minor/observations.

| Item | Status | Evidence |
|------|--------|----------|
| F-05 / N-01 long unbroken name (390, KK) | FIXED | 117-char unbroken name: cell 324 px wide, 78 px tall, scrollWidth 390. var/qa3/longname_kk_390.png, projects_kk_390.png |
| F-07 project page after upload (KK 390) | FIXED | After upload+processing: no stale "Файл принят", row shows Қазақша / Аяқталды / Индекстелген, inline "Өңдеу кезеңдері" lists 3 executed stages with ms. f07_kk.json, f07_kk2.json, f07_after_upload_kk_390.png |
| F-14 / N-02 review start | FIXED | Click -> session URL + "Запуск"/"Іске қосылуда" state with disabled button after 253 ms (RU) / 334 ms (KK 390); stage text "Загрузка данных проекта" -> "Анализ моделью" (RU); pending decision at ~32 s (RU) with warning finding "Внимание / Не рассмотрено", KK likewise (status pending_decision, stage human_review). review_start_ru2.json, review_start_kk_390.json, review_pending_ru_1440.png, review_kk_390.png |
| F-20 unnamed form fields | FIXED | document.querySelectorAll sweep on 10 routes x RU/KK x 1440/390 (incl. /research, /reviews, /assistant, /projects): 0 inputs/selects/textareas without id and name. sweep.json |
| N-04 KK decimal in elapsed time | FIXED (code only) | chat-answer.tsx:159 formats with comma for both locales; live assistant not run (instructed). |
| N-05 native "Файл не выбран" in KK | FIXED | File input is display:none with aria-label "PDF жүктеу"; visible control is a localized button; no Russian native text in a11y tree. |
| NEW field validation badge (total_amount) | FIXED | Restored 1 120 000,00: "Автоматты тексеру: Ережемен тексерілді" (ok); UI correction to 1 120 001,00: "Тексеру қажет" (warning), API validation_status warning; restore via UI: ok again. badge_warning_kk_1440.png, badge_restored_kk_1440.png. Final state: 1120000.00 / ok |
| Dates dd.mm.yyyy | FIXED | Projects list "06.11.2026" in KK; no ISO/US dates on 10 routes x 2 locales x 2 widths except data (research experiment name "..._2026-11-04", ignored per brief). |
| Console / failed requests | OK | No console messages (incl. issues) on /research, /validation, /assistant, /reviews, project page, analyzer; all fetch/xhr 200. No horizontal overflow (scrollWidth == viewport) on all 10 routes, both locales, 1440 and 390. |

## New findings

### Q3-1 [minor, observation] Corrected field header badge hides auto-validation state
- Steps: analyzer, total_amount, correct to 1120001.00 (contract vs BoQ mismatch).
- Expected (arguably): visible warning signal on the card header. Actual: header badge stays "Түзетілді" (review status); the warning appears only in the secondary line "Автоматты тексеру: Тексеру қажет". Un-reviewed fields (contract_date) do show the warning in the header. By design per F-11 but easy to miss.
- Evidence: badge_warning_kk_1440.png

### Q3-2 [minor, observation] Contract date flips to "Тексеру қажет" with a mismatching total
- Steps: same mismatch correction. contract_date validation_status went ok -> warning (API confirmed) and returned to ok after restore. Likely deliberate (VAT rate by contract date is part of the compare finding) but the field's warning has no stated reason on its card.

### Note
- With only the info-severity finding (matching state) a review session completes at once with queue 0 ("Сессия завершена"); a pending decision appears only when the mismatch creates a warning finding (verified). Not a bug.
- resize_page cannot go below 500 px in this browser; 390 was tested via device emulation.

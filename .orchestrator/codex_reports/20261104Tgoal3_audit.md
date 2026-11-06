# Independent frontend completion audit

Read-only source audit, except this explicitly authorized report. Reused the
existing reviewer agent. Read CODEX_GOAL.md, QA_REPORT.md, reports
20261104T122700Z.md/20261104T123900Z.md, current implementation and relevant tests.
No server, build, model call or test suite was started by this reviewer.

## Evidence boundary

Inspected actual logs: web/.smoke/goal2-tests.log records 824 tests / 55 files;
goal2-lint.log records a clean lint invocation; goal2-e2e-verified.log records
responsive.spec.ts and workflow.spec.ts passing (2 passed, 19.2s). The latter
uses a scripted model protocol fixture, real API/tools/DB/worker and synthetic
PDF. Screenshot artifacts exist under web/.smoke/playwright/results/.
These logs precede current goal3 changes; they do not prove newly edited paths.
They do not prove the ordinary orchestrator frontend3100 has been updated.

Status: **implemented** = source and appropriate tests exist; **partial** = a
specific requirement or proof remains missing. A missing live failure-path test
does not mean the implementation is wrong, but cannot establish that live path.

## QA requirement matrix

| ID | Current evidence | Remaining proof / action |
|---|---|---|
| F01 | project-store.ts + providers.tsx restore selected project before consumers; providers.test.ts covers persistence, cross-tab, denied storage and quota; responsive E2E selects an older project across reload. | Implemented and browser-verified for reload. Unknown/deleted selection intentionally falls back to an available project. |
| F02 | Route layouts carry metadata; shell.tsx updates title by route/locale; icon.svg and favicon.ico/route.ts exist. Responsive E2E checks title suffix and favicon MIME; report records SSR title verification. | Exact localized KK title after client navigation is not asserted: static metadata is RU and Next previously overwrote an effect-only title. Verify exact translated title after settling, not only suffix. |
| F03 | globals.css contains min-width/max-width containment plus positioned table scroll wrappers; responsive E2E verifies scrollWidth <=390 on dashboard/projects/workspace across RU/KK and light/dark. | Implemented with direct browser evidence. |
| F04 | projects-page.tsx uses filtered count and separate localized no-search-results copy; named search control. | Source implemented; no dedicated filtered-empty browser assertion found. Add/extend mounted or browser search check. |
| F05 | project-name strong wraps anywhere, heading wraps, child min-width0; responsive E2E substitutes a long unbroken synthetic DOM name. | Implemented; E2E checks page width after substitution. This is DOM layout evidence, not server name-limit testing. |
| F06 | api-problem.tsx + api-error-copy.ts map stable codes/types/status to RU/KK; API tests cover corrupt/encrypted/duplicate/validation/auth. job-progress.tsx shows localized category. Current review history uses apiErrorCopy; synchronous local form validation stays visible. Root's latest source also localizes Research Problem/finalRefusal, replaces CallDetails raw Error, and hides raw validation failure. | Source followup complete for identified diagnostic paths; root must record final tests after these edits. See priority findings and resolved-on-recheck notes below. |
| F07 | upload-dropzone.tsx receipt says only file accepted; JobProgress terminal effect refreshes document; project-documents aggregate polls current language/status. documents-list.test.ts verifies aggregate completion/polling. | Implemented; workflow E2E proves upload→complete. No dedicated live assertion for unknown→detected-language transition in this batch. |
| F08 | Staged file selection allows changing doc_type before explicit upload; new key when type changes; upload-dropzone.test.ts covers selected type change. | Implemented; staged upload is exercised by full browser workflow. |
| F09 | Analyzer has separate LLM reprocess control; client sends explicit [rule,llm], ordinary action [rule]; api/jobs.test.ts verifies transport. | Partial live proof: no browser/API evidence that this new control actually exercises the LLM fallback with a fixture missing rule fields. Existing all-rule PDF is insufficient. |
| F10 | Analyzer shows saved-prior-results notice after CANCELLED when fields/BoQ remain. Dedicated source/component checks exist. | Implemented branch; live cancel/reprocess-and-retained-results scenario still missing from current E2E. |
| F11 | field-card.tsx puts latest human decision in heading, labels automatic validation separately, shows rejected for rejected null. field-card/status-design tests cover decisions and rejection. | Implemented; workflow browser-verified approval. Correct/reject branches have mounted evidence, not new live browser evidence. |
| F12 | finding-copy.ts findingDate gives dd.mm.yyyy; finding history and current review history use it, with unit coverage. Root's latest source now applies it to validation run.finished_at as well. | Source followup complete; root must verify the main KK validation header after latest edit. |
| F13 | finding-copy.ts maps 19 current v1 rule IDs to deterministic RU/KK text, facts and readable VAT labels; unknown future versions retain labelled source. finding-copy.test.ts tests all rules/variants. | Implemented for current rule versions. Original server explanation is deliberately available as labelled source; independent native-speaker review remains unproven. |
| F14 | formatAmount removes only redundant zeros, retains significant digits/minimum two decimals; FindingSummary uses it. SessionWait provides elapsed start/recover feedback. decimal/finding-copy tests cover precision. | Implemented; live slow start/recovery progress visibility is not in browser workflow. Raw historical corrected_value/full JSON intentionally remain source artifacts. |
| F15 | chat.ts warning labels/prefix handling, AnswerPanel verified=false/true/unknown numeric semantics and completed elapsed time; chat-answer tests cover labels/flag. | Implemented; E2E sees a real trace from scripted provider. Live ungrounded-numbers replacement and warning scenarios are not newly browser-exercised. |
| F16 | Assistant answer label replaces generic model-text label; pending/completed timers; assistant-page.test.ts covers timing and later renders. | Implemented; completed answer visible in browser workflow. |
| F17 | CallsInspector normal requests include_raw:false; selected drawer loads raw page lazily; query key includes status/outcome/attempts/live to refresh final result. research-inspector.test.ts covers lazy load and terminal update. | Implemented with mounted transport evidence. Browser Research Lab drawer/raw network check not in the two E2Es. API only offers page-level raw, so selecting one call loads its page of up to50. |
| F18 | Sidebar bounded to100dvh and scrollable; responsive E2E opens drawer, checks settings in viewport and navigates to it at390px. | Implemented and browser-verified for reported scenario. |
| F19 | .form-stack textarea inherits UI font. | Implemented low-impact style fix; no separate exact computed-font assertion found. |
| F20 | Reported project/analyzer/deadline inputs/selects now carry names; locale select has explicit accessible label. Responsive E2E checks unnamed fields on dashboard/projects/workspace. | Reported controls fixed. Analyzer is exercised by axe but its unnamed-field count is not explicitly asserted. Review-session selectors/restore input still lack names; extend only if interpreting requirement globally. |

## Production frontend requirements

| ID | Current evidence | Remaining proof / action |
|---|---|---|
| B1 | app/api/[...path]/route.ts injects server-only token, streams request/response, preserves range/ETag/Location etc, enforces Origin/Fetch-Metadata, strips cookies/CORS/hop headers. client uses /api/v1; route/auth/upstream tests exist. Browser workflow rejects direct API and browser Authorization. | Implemented; dedicated tests are appropriate evidence for protocol edge cases absent from happy path. No new blocker found in this pass. |
| B2 | Pinned Playwright/axe; e2e workflow proves real create→synthetic upload→worker→painted bbox→approval→validation→assistant list_findings trace; axe five pages RU/light, KK/dark. goal2 log2passed. | Implemented for explicit scripted-provider model protocol; does not prove local-model quality, other languages/themes/mobile combinations outside tested scope, or API8001 chat performance. |
| B3 | Documents consume latest_job/index_status; normal path has no per-doc jobs calls; project-documents query polls while live; >100 documents virtualized with paged accessible alternative. documents-list.test.ts exercises205rows, aggregate polling and legacy fallback. Earlier real documents smoke recorded1GET/0jobGETs. | Implemented within document-table scope. Large-table browser geometry/focus was not established by earlier jsdom virtualizer stub; current E2E uses a small fixture. |
| B5 | Chat verified flag explained; ReviewSession optional resumable, recoverReview POST, recover action only stalled+resumable; wrong-project/double-submit/cache reconciliation guards. review lifecycle/transport tests. | Implemented client; current goal3 backend recovery integration tests are owned by root and must be recorded from their actual terminal output. No live browser stalled→recover path yet. |
| B6 | global-error.tsx and local PDF/chat ComponentBoundary; boundary mounted retry regression. | Implemented with component evidence; browser-induced PDF/chat render crash isolation not in happy path. |
| B10 | Staged selection key passed to XHR upload, manual retry reuses it, new selection/type gets new key; byte progress distinguishes transfer completion/server acceptance; size/extension/PDF header validation. upload-dropzone and api/upload tests. | Implemented; live XHR upload passed. Lost-response retry, quota/type/size errors and progress phases have deterministic tests rather than live injected failures. |
| B12 | AbortController per chat turn; signal reaches fetch; cancel resets browser wait, allows next turn, rejects late responses; unmount cleanup. assistant-page/api-chat tests. | Implemented with mounted transport evidence. New live browser cancellation case is missing; text correctly does not promise server compute/budget cancellation. |

## Prioritized remaining frontend findings

1. **F12 incomplete: validation run date still locale-dependent.**
   validation-page.tsx:29 uses toLocaleString(formatLocale), while only finding
   and session history switched to findingDate. Use the explicit formatter in
   the main run header; test KK run.finished_at and browser validation date.
2. **F06 incomplete: Research Lab mutation errors bypass localized API errors.**
   research-page.tsx:40-44 renders errorText; :464 stores it as finalRefusal.
   lib/research.ts:57+ concatenates backend title/detail/details/Pydantic text.
   A refused freeze/final creation therefore still shows raw English in RU/KK.
   Use localized structured problem rendering in both paths, retaining explicitly
   labelled source diagnostics separately only where useful for a researcher.
3. **F06 incomplete: validation run failure prints raw diagnostic.**
   validation-page.tsx:33 directly renders run.error. A failed rule group can
   display English infrastructure text. Present localized failure guidance;
   source diagnostic should be clearly labelled rather than the primary message.
4. **History slug parsing: resolved on current source recheck.**
   apiErrorCopy now splits URI tails on both slash and colon, so the current
   urn:qurylys:<slug> history representation is recognized. The earlier warning
   was based on the preceding source revision; do not carry it forward as open.

### Root fixes landed during this audit

Re-read the current files after root's message: validation run dates now use
findingDate; raw validation run.error is no longer presented as primary text;
Research Problem now delegates to ApiProblem, finalRefusal uses apiErrorCopy,
and CallDetails shows localized error presence. Root is adding exact localized
title assertions plus a title observer.
These address findings1-3 in source; the table above records why they were found.
Treat them as pending verification until root's final tests/browser results, not
as still-open code defects once those checks pass. No independent test invocation
was made by this reviewer.

No new unsafe action race was confirmed in the reviewed changed flows. Upload,
review/recovery and chat have synchronous guards; model calls are not silently
retried. Research raw output/source JSON is escaped React text, not executable
HTML. Per-page title locale proof is weak as noted above: exact title assertions
should run after client route transitions, because suffix-only checks cannot
detect a Russian title overwriting a Kazakh one.

## Completion verdict

Do not create GOAL_DONE on this audit. Close the specific F06/F12 source gaps,
verify exact KK navigation titles, and gather the explicitly required live
recover/cancel/LLM-reprocess evidence with safe synthetic/local fixtures. Re-run
the necessary frontend gates after final edits. Whole-project readiness is not
established by frontend success; the earlier backend/research limitations remain
tracked by root and are intentionally not repeated here.

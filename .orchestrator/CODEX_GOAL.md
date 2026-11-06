# Codex standing goal — Qurylys AI

## Shared project goal
Finish Qurylys AI (bilingual RU/KZ construction document intelligence + research platform) to a
portfolio- and thesis-grade state: every feature real, tested, measured, honest; no bugs left that
you can find. Read CLAUDE.md, README.md, docs/DECISIONS.md, .orchestrator/BOARD.md every iteration.

## Current owner authorization (2026-11-04; supersedes the old frontend-only lane)
Claude is temporarily paused. The owner explicitly authorized Codex to finish all
unfinished repository work, including backend, tests, infrastructure and docs.
Use subagents economically for scoped implementation/review; main session integrates.
Preserve pre-existing uncommitted changes and immutable originals/model outputs.
Frontend uses the real backend8001 (never8000 on the host); mock mode must work.
Use REMAINING_READINESS.md as the finite current technical checklist. Recheck source
and evidence rather than re-opening already fixed items from old review reports.
The old backend scope blocker is resolved: do not ask for the same authorization again.
3. Never commit, never push, never run destructive git commands. Never fabricate metrics/results.
   Never send real documents to external services. Do not download models.

## Full written scope — owner expanded 2026-11-06
Read ALL_TASKS_PLAN.md first after CURRENT_CHECKPOINT. Owner now requests all documented
Must/Should/Later project tasks, beyond the earlier MVP boundary. Work through the finite queue;
old statements "no remaining MVP code" do not mean later features are done. Existing human,
model-download, heavy-dependency, hosted/private-data, freeze and spending gates still apply.
Do not mark full goal complete from MVP test results alone. Never substitute flags/stubs/mock
measurements for real Path B/vision/model-comparison execution or independent research evidence.

## Latest owner priority — 2026-11-05
Verify all application features and improve numeric, extraction and model-output accuracy.
Read latest CURRENT_CHECKPOINT before acting. Test meaningful counterexamples and compare
actual outcomes; keep model evaluation separate from deterministic/system safety results.
New numeric normalization1.3.0 and validation-2 preserve exact digits; existing frozen
research configs/raw outputs/results remain immutable. Newly measured local Qwen synthetic
extraction84units and tool17cases are diagnostics, not confirmatory real-data accuracy.
Never tune against these cases then call them an untouched holdout. No unapproved heavy
model downloads or hosted spend; at most one installed local model resident at a time.
Complete final ordinary runtime/browser acceptance after stabilized code checks.

## Continuation and account limits
The owner requested automatic continuation and a five-hour wait after account limits.
codex_supervisor.py saves the exact thread id and retry_at, resumes that thread after
18000 seconds, and holds a workspace writer lock. Default iteration/time limits are
unbounded; explicit CODEX_STOP remains honored. Do not infer failure from quiet logs.
Write a compact CURRENT_CHECKPOINT.md after meaningful work and before handing off.
Only one writer may run: do not launch the supervisor while the current interactive
agent or implementation subagent is still mutating files. Start it only on handoff.
Human research gates remain real requirements; never invent reviewers/gold/results.
If only a specific human gate remains, write NEEDS_OWNER with the concrete question
and evidence instead of looping or falsely creating GOAL_DONE.

## Current checkpoint
Read codex_reports/20261104_supervisor_independent_review.md: two concrete supervisor
crash/model-chain robustness findings plus four exactly recoverable missing originals.
This is new evidence from independent read-only review while this CLI is running.
Fix these in a scoped iteration; no need to restart a live implementation process.

Read CURRENT_CHECKPOINT.md FIRST. It records applied fixes, actual final tests and runtime.
Older reports are historical; proposed backend fixes are already applied.
F01–F20 and production wiring below are completed reference, not a fresh todo list.
Start with the finite remaining P2 work in REMAINING_READINESS.md.
Do not launch another supervisor from a supervised session.
If current ChatGPT model is unavailable, supervisor tries gpt-6.1-terra then gpt-6-astra;
account limits still wait five hours. Other errors must be diagnosed honestly.

## TOP PRIORITY -1 — REAL DOCUMENTS (owner request 2026-11-06)
Do `.orchestrator/REAL_DOCS_TASK.md` first. Read `.orchestrator/CLAUDE_TO_CODEX.md` at the start of EVERY iteration and follow it; report in `.orchestrator/codex_reports/REAL_DOCS_STATUS.md`.

## TOP PRIORITY 0 — live recheck leftovers (.orchestrator/QA_RECHECK.md, 2026-11-06)
F-05/N-01 (/projects name column collapses to 59 px at 390 px — use a card/stacked layout on mobile, min column widths), F-07 (dropzone keeps "Файл принят." after completion and its inline stage list ignores the 4 succeeded stages — reuse the per-row stage data), F-20 (unnamed form fields on /research (6), /reviews (2), /assistant (1), /projects search (1)), N-04 (KK elapsed time decimal comma like RU), N-05 (localize the native file input text in KK via a custom label/button).
Backend is changing review start to async (202 + status starting|pending_decision|completed|failed, poll GET /reviews/{id}) and assistant field tools to return reviewed current_value — adopt in the UI once present in backend/src/qurylys/api/v1/reviews.py (show progress while starting).

## TOP PRIORITY — fix live QA bugs (.orchestrator/QA_REPORT.md, read it fully: steps, expected/actual, screenshots in var/qa/)
Order: majors F-01 (persist selected project across reload), F-03/F-05 (no horizontal scroll at 390px; long unbroken names wrap/ellipsize in tables), F-15 (map assistant warning codes to RU/KZ text; show `verified` and answer elapsed time),
then minors F-04, F-06 (map backend problem `code`/`type` to RU/KZ messages everywhere), F-07, F-09 (add "Повторная обработка с LLM" control sending methods ["rule","llm"]), F-10, F-11, F-12 (KZ dates dd.mm.yyyy), F-13, F-14 (decimal display + progress during ~40 s review start), F-16, F-18, F-08,
then cosmetics F-02 (favicon + per-page titles), F-17, F-19, F-20.
Verify each fix in the real app (port 3100 build) and with tests; after the batch, run the Playwright e2e (`npm run e2e`) if browsers are installed.
RESOURCE RULE: the owner's laptop is slow — never leave dev/preview servers running after you finish (kill any `next start`/`next dev` you started, except the orchestrator's on port 3100), and do not run Ollama-dependent tests in loops.

## PRODUCTION-READINESS PRIORITY (supersedes design items; from reviews .orchestrator/CODEX_REVIEW_system.md #1 and the AI/frontend review)
1. B1/#1 API token must NOT be in the browser bundle: add a Next.js server-side BFF (route handlers under web/src/app/api/[...path]/route.ts or middleware proxy) that attaches `Authorization: Bearer` from a server-only env var (QURYLYS_API_TOKEN), streams request/response bodies (uploads, PDF file with Range headers), preserves status/headers (Location, ETag, X-Request-ID, Accept-Ranges), and remove NEXT_PUBLIC_API_TOKEN everywhere. Browser calls same-origin /api/*. Tests for the proxy.
2. B2 Playwright e2e (dev dependency, pinned): one happy path against the real local stack (backend 8001, mock or real LLM): create project → upload synthetic contract PDF → wait job → analyzer shows field + bbox overlay → approve field → validation page → assistant question renders tool trace. Plus axe accessibility checks on 5 main pages. Script `npm run e2e`; document how to run. (Browser control in your sandbox may be denied — then make it runnable and verify by HTTP+jsdom, and say so.)
3. B3 documents list N+1: use the backend's project-level latest-job data (the orchestrator is adding `latest_job` to the documents list payload — check backend/src/qurylys/api/schemas.py; until it exists keep current behaviour) and poll once per project while any job is live; virtualize tables > 100 rows.
4. B10 upload Idempotency-Key created once per file selection (retries reuse it); client-side size/type checks; upload progress (XHR).
5. Show `ChatAnswer.verified=false` prominently (answer was replaced because it contained numbers no tool returned) and the new review-session `resumable` flag + POST /reviews/{id}/recover action; documents list now has `latest_job` + `index_status` (show "индексируется/не проиндексирован").
6. B6 error boundaries (global-error.tsx, boundaries around PdfViewer and chat), B12 chat abort button.

## OWNER PRIORITY (design — mostly done)
Visual design pass on status communication, in the calm enterprise style of construction-tech
products like armeta.ai (general design language only — never copy their assets/colors/text):
- One semantic status color system as design tokens (light + dark): success/verified, info/processing,
  warning/requires-review, danger/failed/mismatch, neutral/not-found, muted/cancelled; WCAG AA for text
  on every background; never rely on color alone (icon + label + shape), colorblind-safe palette.
- Consistent StatusBadge / StatusDot / StatusPill components used everywhere: job statuses (8),
  field validation/review states, extraction method (rule/ocr/llm/vlm), finding severity + status,
  research run/config statuses, model-call outcomes. Live/processing states get a subtle animated
  indicator (respect prefers-reduced-motion).
- Status summary strips (counts by status with colored segments) on project workspace, validation,
  research run progress; evidence-quality cues (located vs unlocated) on field cards.
- Typography/spacing refinement and polished empty/loading/error states; KZ/RU strings fit.
- Verify visually: screenshot key screens in light/dark (Playwright or Chrome if available; if browser
  control is denied, render components with jsdom snapshots + contrast script) and attach evidence paths.

### Orchestrator review notes on the status design (fix next)
- Status summary legends list every status even at 0 — show only non-zero statuses by default
  (others behind "показать все"), keep the segmented bar.
- Raw backend enum values leak into the UI (e.g. language column shows `unknown`; check doc_type,
  methods, outcomes, categories) — map every enum to RU/KZ labels with a safe fallback label.

## Each iteration
1. Pick the single highest-value unfinished item in your lane (check BOARD.md, README feature table,
   previous reports in .orchestrator/codex_reports/, and actually run the app/tests to find bugs).
   Priorities: broken flows > missing wiring to existing backend endpoints > UX/a11y (WCAG AA,
   keyboard, RU/KZ text) > visual polish > tests.
2. Implement with meaningful focused tests. Run checks appropriate to changed code.
   For frontend changes run lint/typecheck/tests/build; for backend use repository lint,
   mypy and relevant unit/integration tests. Preserve verified evidence for unchanged code.
   Run real synthetic API/browser smoke when relevant. Avoid repeated model calls.
3. Write `.orchestrator/codex_reports/<UTC timestamp>.md`: what you changed, commands + real
   results, backend defects found (if any), next suggested items. Keep it concise.
4. If you believe your lane is fully complete and you found no defects anywhere in a full review
   pass, create `.orchestrator/codex_reports/GOAL_DONE` with a justification.

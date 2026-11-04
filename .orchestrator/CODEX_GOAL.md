# Codex standing goal — Qurylys AI

## Shared project goal
Finish Qurylys AI (bilingual RU/KZ construction document intelligence + research platform) to a
portfolio- and thesis-grade state: every feature real, tested, measured, honest; no bugs left that
you can find. Read CLAUDE.md, README.md, docs/DECISIONS.md, .orchestrator/BOARD.md every iteration.

## Your lane (strict — other agents write the rest concurrently)
1. OWNER of `web/` (Next.js UI): build, polish and fix all screens so they work against the REAL
   backend at http://localhost:8001 (never 8000). Mock mode must keep working.
2. READ-ONLY reviewer of everything else: you may read any file but must NOT modify anything outside
   `web/` and `.orchestrator/codex_reports/`. Report backend/research/security defects you find in
   your iteration report (file:line, failing scenario, fix) — the orchestrator dispatches fixes.
3. Never commit, never push, never run destructive git commands. Never fabricate metrics/results.
   Never send real documents to external services. Do not download models.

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
2. Implement it with tests. Gates before finishing: `npm run lint`, `npm run typecheck`,
   `npm test`, `npm run build` (in web/) all pass. Run a real smoke against the API when relevant.
3. Write `.orchestrator/codex_reports/<UTC timestamp>.md`: what you changed, commands + real
   results, backend defects found (if any), next suggested items. Keep it concise.
4. If you believe your lane is fully complete and you found no defects anywhere in a full review
   pass, create `.orchestrator/codex_reports/GOAL_DONE` with a justification.

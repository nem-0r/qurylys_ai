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

## OWNER PRIORITY (do this first, may take several iterations)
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

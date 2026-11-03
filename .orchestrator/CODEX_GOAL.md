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

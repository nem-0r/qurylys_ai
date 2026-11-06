# Frontend QA recheck — 2026-11-06

Implemented in `web/` only; no commits. Read `.orchestrator/QA_RECHECK.md` and inspected the original `var/qa2/F05_longname_mobile.png`. Existing unrelated supervisor-lock/document changes were left alone.

## Item evidence

| Item | Implementation | Verification and limits |
| --- | --- | --- |
| F-05 / N-01 | `/projects` uses stacked, labelled card rows at <=640px. Desktop name cells have a 240px minimum; mobile uses the full card width, wraps unbroken strings, clamps names to three lines and ellipsizes descriptions. Actions wrap. | `web/src/components/projects-page.tsx`, `web/src/app/globals.css`. Added `web/e2e/qa-recheck.spec.ts`: 390px name width >200px, height <80px, no horizontal overflow, screenshot capture. Browser execution blocked; no new visual evidence is claimed. |
| F-07 | Removed the persistent upload acceptance sentence. Added shared `useProjectJob` query keyed by job ID/status; the receipt and per-row panel fetch the same authoritative stages. Aggregate polling still drives status; no second interval is introduced. | Passing `web/src/lib/api/polling-stages.test.ts`: empty queued receipt transitions to four succeeded stages; row/receipt text matches; exactly one details read per status. Updated passing `documents-list.test.ts` verifies aggregate polling plus bounded details reads. Upload lifecycle tests verify the acceptance sentence is absent in both locales. |
| F-20 | Added stable IDs/names to research dataset/config/call filters and three analysis filters, review project/session/decision/field controls, assistant history/message and project archive/search controls. Existing wrapping labels or explicit accessible labels are retained. Review-session identifier has autocomplete disabled. | Lint/typecheck pass. Added e2e checks for named and labelled controls across `/projects`, `/research`, `/reviews`, `/assistant`, workspace, plus JS/console error collection. Live browser console audit remains blocked. |
| N-04 | Elapsed seconds use a decimal-comma formatter in both RU and KK, independent of the host ICU locale data. | Passing RU/KK `web/src/components/chat-answer.test.ts` assertions require `16,3` for 16,250ms. |
| N-05 | Native file input is hidden from display/accessibility navigation. The existing keyboard-operable, localized dropzone button opens it; selected filenames remain localized visible text. Input retains ID/name, accept restrictions and accessible label for file-selection automation. | Upload lifecycle tests pass. Added e2e assertion that native input is hidden, the custom control is visible, and the upload accessibility snapshot excludes `Файл не выбран`. Browser assertion was not executable here. |
| Async review UI (2e33a8c) | Added spacing for the localized async stage/progress indicator and mobile bounds for progress, restore field and session padding. Existing async polling and start guards retained. | Existing RU/KK review rendering/lifecycle tests pass, including localized starting stages and indeterminate progress. Added e2e fixture displaying the Kazakh async checkpoint at 390px without starting model work, checking disabled start, overflow and screenshot capture. Pixel-level sanity check remains blocked. |

## Gates

- `npm run lint`: PASS.
- `npm run typecheck`: PASS.
- `npm test -- --maxWorkers=1`: PASS — 61 files, 885 passed, 2 skipped.
- `npm run build`: PASS — production build compiled, TypeScript and static generation completed.
- `git diff --check`: PASS.
- `QURYLYS_E2E_EXISTING_SERVER=true QURYLYS_E2E_PORT=3100 npm run e2e`: BLOCKED — all three cases fail during Chrome launch (`Target page, context or browser has been closed`, SIGABRT); no application assertion runs. Existing-server option added to Playwright configuration to avoid starting an additional server.
- `QURYLYS_E2E_PORT=3100 npm run e2e:fallback`: BLOCKED — project load times out because the real BFF/API return HTTP 503 `Database unavailable`. The UI correctly displays the localized API error and retry action. No workflow/model call was reached.

Logs: [lint](../../web/.smoke/qa-recheck/lint.log), [typecheck](../../web/.smoke/qa-recheck/typecheck.log), [tests](../../web/.smoke/qa-recheck/test.log), [build](../../web/.smoke/qa-recheck/build.log), [Playwright](../../web/.smoke/qa-recheck/e2e.log), [fallback](../../web/.smoke/qa-recheck/e2e-fallback.log). Playwright also emitted its report/traces under `web/.smoke/playwright/`.

## Live stack / restart blocker

Port 3100 was left untouched until the final build completed. Then the exact requested restart command was attempted:

```sh
lsof -ti tcp:3100 | xargs kill; cd web && QURYLYS_API_URL=http://localhost:8001 nohup npx next start --hostname 127.0.0.1 --port 3100 > /tmp/claude-501/web.log 2>&1 &
```

The execution sandbox rejected both operations:

```text
kill: 29488: Operation not permitted
zsh:1: nice(5) failed: operation not permitted
```

The original server PID 29488 still listens on 127.0.0.1:3100; the new build exists on disk but a successful serving-process restart cannot be claimed. No additional long-running server was created. Approval policy prevents escalation; computer-use access to Chrome was also unavailable.

Read-only endpoint snapshots after the attempt:

- [Backend health](../../web/.smoke/qa-recheck/backend-health.http): HTTP 200.
- [Backend projects](../../web/.smoke/qa-recheck/backend-projects.http): HTTP 503, `Database unavailable`.
- [BFF projects](../../web/.smoke/qa-recheck/bff-projects.http): same backend HTTP 503.

Remaining operational work: restore backend database availability, restart the production frontend using the command above from an authorized process, then rerun browser/e2e checks. Frontend source/gate fixes are complete; live visual/console verification and end-to-end acceptance are not claimed as passing. Backend configuration and services were not modified; port 8000 was never used.

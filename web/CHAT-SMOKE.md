# AI Assistant verification — 2026-11-04 (Asia/Almaty)

All implementation changes are under `web/`. No commit was created. Backend source was read
for the contract and left unchanged. Backend: **http://localhost:8001**. Production preview:
**http://localhost:3101/assistant**, built with `NEXT_PUBLIC_USE_MOCKS=false` and
`NEXT_PUBLIC_API_URL=http://localhost:8001`.

## Gates

| Check | Result |
| --- | --- |
| `npm run lint` | Pass, no warnings |
| `npm run typecheck` | Pass |
| `npm run test` | Pass: 212 tests across 12 files |
| `npm run build` | Pass: optimized production build, all nine routes |
| `npm run smoke:chat` | Pass: one explicit live integration check |
| `WEB_SMOKE_URL=http://localhost:3101 npm run smoke:http` | Pass: 12 page/asset checks |
| `git diff --check -- web` | Pass |

The chat tests cover request URL/method/body, conversation ID, synthetic wire parity and project
isolation, RFC 9457 status/type mapping, retained partial traces, all five tool statuses,
collapsed timeline structure, pretty JSON arguments, duration and summary display, deterministic
calculation labelling, norm popover triggers, citation links, warning notices, exact usage and
reasoning-field/tag exclusion. Citation tests round-trip URL parameters into the existing
PDF overlay using actual page dimensions, including an already-rotated landscape page, and
reject invalid/out-of-bounds geometry without inventing coordinates.

## Real backend response

Used the existing project `01a1a1f4-717d-7243-9e14-43bfef796f6a`; no project or document was
created. `POST /api/v1/projects/{id}/chat` returned:

- HTTP **503**, `application/problem+json`
- `type`: `https://qurylys.local/errors/model-not-configured`
- `title`: `No chat model configured`
- `detail`: `Set QURYLYS_CHAT_PROVIDER and QURYLYS_CHAT_MODEL_ID`
- Live render-check request ID: `d0a4c7d5-8b7e-4526-8b60-863bd4438aab`

`npm run smoke:chat` uses the real typed client, catches that actual `ApiError`, and passes it
through `ChatFailure` with React's server renderer. It asserts the setup-card label, both env
variable names, setup-doc link and the server's actual request ID. No fetch or API mock is used.
The preview `/assistant` and bundled `/docs/DEV_SETUP.md` both returned HTTP **200**.

A direct POST with `Origin: http://localhost:3101` returned
`Access-Control-Allow-Origin: http://localhost:3101`. The CORS OPTIONS preflight returned
HTTP **200**, the same allow-origin value, and allowed `content-type`. Research and all other
APIs now use the same direct configured origin; `next.config.ts` has no API rewrite.

## Limits

The browser inventory was empty. Native Chrome control was attempted, but the computer-use
tool reported “Computer Use was not approved to use Google Chrome”. Therefore the real-response
smoke is **HTTP plus component rendering**, not a browser click/visual verification. Keyboard
interaction, popover opening, PDF overlay placement and responsive appearance were not verified
in a live browser in this session.

No LLM is configured. Real successful answers, budget exhaustion, provider failures and partial
traces could not be exercised against a configured model; their transport/mapping/rendering
paths were checked with public-contract fixtures. Synthetic fixtures are only used behind
`NEXT_PUBLIC_USE_MOCKS=true` and are visibly labelled. No model or backend configuration was
changed to bypass the actual 503.

To repeat: start the backend on 8001, build the web app with the live public variables, run
`npm run start -- --port 3101`, then run `npm run smoke:chat`. That smoke intentionally expects
the current unconfigured-model response and will fail once a model has been configured.

# Qurylys AI web

A local, single-user construction document review workspace with Russian and Kazakh interfaces. Russian is the default. Copy is in `src/lib/i18n.ts`, `src/lib/kk.ts` and the paired `src/lib/ui-copy.ts` dictionary. The API supports an optional shared bearer token; multi-user authentication is not implemented.

The native language selector in the top bar and Settings switches screen controls without reloading, clearing forms or replacing the API cache. Supported locale codes are `ru` and `kk` (Kazakh's HTML/Intl code; the product also uses the display abbreviation KZ). The browser stores `qurylys-locale`, restores it before hydration, synchronizes changes between tabs and updates the document's `lang` attribute. Blocked storage still permits switching for the current page. Server HTML and the first hydration render use Russian; React then reads the restored locale. Documents, project names, model answers, raw JSON, explicitly labelled source diagnostics, protocol tokens and synthetic fixture content retain their original language. API problems are mapped to RU/KK messages by stable code/type/status. Counters use the selected Intl locale; dates use the shared `date-time` formatter: dd.mm.yyyy or dd.mm.yyyy HH:MM in Asia/Almaty for both locales, with ISO retained in title/datetime attributes (calendar dates keep their original day); exact decimal strings never pass through floating point. Kazakh translation has not had an independent native-speaker terminology review.

## Real-stack browser checks (B2)

`npm run e2e` uses pinned Playwright and axe-core, builds the live frontend, starts
its own production Next server on `127.0.0.1:3120`, and stops that server on exit.
It never reuses another frontend. By default the backend must already be running on **8001**
with PostgreSQL, Redis and the ordinary Celery worker. No API responses are mocked.
Set `QURYLYS_API_TOKEN` in the shell if the backend requires it; only Next receives
the token. `QURYLYS_E2E_PORT` selects another free frontend port. Remote backends
and port 8000 are rejected before testing.

The default browser is the installed Google Chrome (`PLAYWRIGHT_CHANNEL=chrome`).
For Playwright's managed Chromium, install it with `npx playwright install chromium`
and run with `PLAYWRIGHT_CHANNEL=chromium`. No browser or model is downloaded by
`npm run e2e`. A denied browser launch is a failed test, never a silent skip.

The workflow scenario creates a uniquely named project with hosted calls disabled,
uploads only `public/demo-contract.pdf`, waits up to 60 seconds for the real worker,
selects a located contract field, checks a painted PDF and a visible bbox, approves
the field, verifies the stored review, requests rule+LLM reprocessing, checks that
the previous human decision survives, runs validation, and asks the assistant for
findings. A non-empty successful `list_findings` tool trace is required. A 503 setup
card, failed job, missing overlay or empty trace fails the test. There are no
automatic retries of writes/model calls. Test projects/append-only reviews remain
as synthetic evidence; the test does not delete records or restart shared services.

Reprocessing uses the worker's existing extraction configuration and may finish
partially when LLM extraction is unavailable or rejected by validators. The test
requires this status to be visible; it does not infer extraction accuracy. It may
load an already configured local model, but never downloads one or enables hosted
calls on the synthetic project. Run without competing heavy workloads.

For the explicit browser-cancellation check, start the scripted fixture with
`QURYLYS_E2E_MODEL_DELAY_MS=1500 npm run e2e:chat-mock` and add
`QURYLYS_E2E_CANCEL_CHECK=true` to the E2E command below. This adds a pending request,
browser cancellation and a successful follow-up request; it asserts the fixture
model id and does not claim to cancel server computation.

Configure a local tool-capable LLM, or run the small scripted protocol fixture:

```sh
# Terminal 1, from web/: no LLM, no external request, no prompt logging
npm run e2e:chat-mock

# Terminal 2, from backend/: an isolated test API; keep the ordinary 8001 API running.
QURYLYS_CHAT_PROVIDER=openai_compatible \
QURYLYS_CHAT_MODEL_ID=qurylys-e2e-scripted \
QURYLYS_HOSTED_LLM_BASE_URL=http://127.0.0.1:8019/v1 \
QURYLYS_HOSTED_LLM_ENABLED=false \
uv run uvicorn qurylys.api.main:app --host 127.0.0.1 --port 8002

# Terminal 3, from web/ (worker and database already running)
QURYLYS_E2E_ALLOW_ISOLATED_API=true QURYLYS_API_URL=http://127.0.0.1:8002 npm run e2e
```

Stop the test API and fixture with Ctrl+C when finished. The default E2E upstream
remains localhost:8001. The explicit isolated-test flag permits only a loopback
API on 8002; port 8000 and external APIs stay forbidden. Playwright uses a separate
`.next-e2e` build directory so it does not rewrite a running `.next` build.

The fixture replaces only the OpenAI model protocol. The real backend executes
`list_findings` against the current project and returns its real trace. Fixture
usage fields are protocol placeholders, not measured model-token counts. It only
accepts its named model; it cannot serve extraction/research models. Real models
may choose a different tool or fail; that result is kept as a test failure.

axe checks WCAG 2 A/AA and 2.1 A/AA on five loaded pages: projects, workspace,
analyzer, validation and assistant, in RU/light and KK/dark. Full-page PNGs, axe
JSON attachments, failure traces and the HTML report live under
`.smoke/playwright/`. Automated axe checks do not establish complete WCAG compliance.

If the sandbox denies browser launch, the explicit degraded check is:

```sh
# Terminal 1, from web/: live build, same server-only API/token environment
NEXT_PUBLIC_USE_MOCKS=false npm run build
QURYLYS_API_URL=http://localhost:8001 npm run start -- --hostname 127.0.0.1 --port 3120
# Terminal 2, from web/
NEXT_PUBLIC_USE_MOCKS=false npm run e2e:fallback
```

This mounts the real React shell/screens, creates a project through its dialog,
uploads the synthetic PDF through real multipart HTTP/BFF, waits for the real
worker, checks byte-identical original, real field geometry, a mounted overlay,
persisted approval, validation and the assistant/tool trace. Upload HTTP, Next
navigation and PDF.js/canvas/resize are explicitly separate: the latter three are
stubbed in jsdom. Five-page axe DOM checks exclude `color-contrast`, which jsdom
cannot measure. Run `npm run check:contrast` separately for token pairs. HTML/JSON
artifacts go to `.smoke/e2e-fallback/`; they are not screenshots, pixel QA or browser
accessibility evidence. Missing chat configuration still fails after recording the
available checks; the fallback does not conceal an incomplete happy path.

## Development server

Use Node.js 24+ and npm (verified with Node 24.22.2 / npm 11.19.1).

```sh
cd web
cp .env.example .env.local
npm ci
npm run dev -- --port 3101
```

Open http://localhost:3101. `.env.example` connects to the real backend. To keep synthetic demo data available, set `NEXT_PUBLIC_USE_MOCKS=true`. Live configuration:

```dotenv
QURYLYS_API_URL=http://localhost:8001
NEXT_PUBLIC_USE_MOCKS=false
# Set only when the backend uses QURYLYS_API_TOKEN:
QURYLYS_API_TOKEN=
```

The browser calls only same-origin `/api/v1/*`. The Next.js route handler at
`src/app/api/[...path]/route.ts` forwards requests to the server-only
`QURYLYS_API_URL` (default `http://localhost:8001`) and attaches
`Authorization: Bearer` from **server-only** `QURYLYS_API_TOKEN`. Set the same token
on Next.js and the backend when authentication is enabled. Restart Next.js after
changing server variables; these values are read at request time and need no rebuild.
Remove the old public token variable from local configuration and rotate a token
that was previously built into client assets. Never use a `NEXT_PUBLIC_` prefix for secrets.
Only `NEXT_PUBLIC_USE_MOCKS` is compiled into the client and requires rebuilding.
Production preview: `npm run build && npm start`. Demo mode needs no backend;
live errors remain errors, with RU/KK configuration guidance on 401.

The proxy streams request and response bodies without parsing PDFs or multipart
uploads, passes Range/If-Range and conditional headers, and preserves upstream
status, Location, ETag, X-Request-ID, Accept-Ranges and problem bodies. It never
follows upstream redirects. Hop-by-hop, cookie and cross-origin CORS headers are
removed; responses and upstream requests use `no-store`. Browser cross-origin
requests are rejected using Origin/Fetch Metadata, including simple multipart POSTs.
Missing browser metadata permits local CLI tests, not remote authentication.
The upstream must be an origin, without embedded credentials, path, query or fragment.

This remains a **local single-user workspace**: the BFF uses one shared server
identity, with no user login/session. Keep Next.js and the backend on loopback
(e.g. `npm run dev -- --hostname 127.0.0.1 --port 3101`); a public deployment requires
separate user authentication. The proxy itself does not establish that boundary.

```sh
npm test -- src/app/api src/lib/api/auth.test.ts
# Start Next with QURYLYS_API_URL=http://localhost:8001 and your server token first:
WEB_SMOKE_URL=http://127.0.0.1:3101 npm run smoke:bff
```

`smoke:bff` exercises actual Next HTTP delivery to the local backend: create one
synthetic project, upload only `public/demo-contract.pdf`, replay the same
idempotency key, compare original bytes, request a 32-byte PDF range, read research,
and check CSRF rejection and a real 422 problem. It makes no explicit model request
or external service call and does not assert worker/model results. Ordinary upload
still enqueues the configured worker. Evidence: `.smoke/bff-api-smoke.json`.
Unit tests separately verify authenticated upstream headers, chunk streaming,
redirects, conditional/bodyless responses, cancellation and failure handling.

Existing `smoke:projects`, `smoke:auth`, `smoke:analyzer` and other Vitest live scripts
are **standalone backend transport/component checks**, not Next/browser evidence.
Their Node-only `scripts/live-transport.ts` adapter resolves the client's relative
API paths against `QURYLYS_API_URL` and adds `QURYLYS_API_TOKEN` outside browser code.
Their direct backend CORS checks remain useful separately; the browser uses the BFF.

## Implemented workflows

- Responsive navigation, project switcher, persisted RU/KZ interface language and light/dark theme, keyboard focus indicators, mobile navigation, accessible Radix dialogs and explicit loading/error/empty states.
- Project creation, searchable project table, workspace and PDF dropzone (25 MiB limit and PDF header check), original-file access and all eight processing states. Jobs poll `/jobs/{id}` with exponential backoff from 1 to 30 seconds and stop at COMPLETED, PARTIALLY_COMPLETED, FAILED or CANCELLED.
- Cancel active document jobs from the workspace/upload receipt or Analyzer. Queued jobs cancel immediately; running jobs display the server's `cancel_requested` flag while polling continues. Cancellation errors refresh server state without automatically replaying the request. Original PDFs and previous extraction snapshots stay available, and a terminal job permits a fresh reprocessing job.
- PDF/field split view, direct page-number entry with PDF page bounds, arrow navigation, zoom, source overlays, rule/OCR/LLM/VLM method styles, validation states, approval and reason-required corrections. Original extracted values stay immutable; corrections and approvals append to review history.
- Analyzer BoQ snapshots from `/documents/{id}/boq-lines`, including item, section, subtotal, total and VAT rows. Exact decimal strings, normalized/raw units, raw cell text, parse flags and extraction provenance stay visible. Every row and cell has its own PDF page/source action; cells on other pages use that page's dimensions. BoQ snapshots are read-only; findings are reviewed in Validation.
- Project validation calls the real synchronous validation endpoint. Findings use the API's five categories, full cursor pagination pinned to one run, exact decimal operands, affected field names/BoQ rows and all document evidence links. Review decisions use optimistic versions and append-only server history. Failed and never-started runs remain distinct from completed checks without findings. Differences between contract and BoQ are not automatically errors.
- Review sessions at `/reviews`, linked from Validation: start, restore by ID or project-specific URL, inspect the pending finding/evidence, confirm/dismiss/correct linked extracted fields, and read server history and the final report. Stalled, failed-validation and truncated sessions remain explicit; completing the queue is not a clean-project claim.
- Project-isolated assistant conversation using the real chat API, with per-answer citations, warnings, usage and collapsible tool timelines. No chain-of-thought is displayed.
- Research Lab uses the research API for experiment creation/freeze, pilot/final run creation, progress, cursor-paginated calls and start/pause/resume/cancel. Config statuses (draft/frozen/superseded) and run kinds/statuses are separate. The matrix counts all planned call pages, including model and infrastructure failures. Analysis results remain empty until the API exposes them.

## Demo boundaries

Every screen displays **Демо-данные / Демо-деректер** in the shared top bar when `NEXT_PUBLIC_USE_MOCKS=true`. The fixture project, PDFs, extracted values, validation finding and assistant answer are explicitly synthetic. No model, OCR or processing service is called. The PDFs have synthetic-data notices. The KZ BoQ uses a byte-identical copy of `datasets/synthetic/boq_kk_split_rows.pdf` and the actual deterministic extraction captured by the live smoke; only fixture IDs are replaced. Its source is `backend/scripts/make_synthetic_pdfs.py`.

Mock changes live only in browser memory and reset on reload. Uploaded originals use object URLs and remain in memory until the page unloads; they are never sent to a server in demo mode. Uploads stay QUEUED with no extracted fields until explicitly cancelled. Cancellation updates only the selected job and preserves its original; reprocessing creates another queued job without inventing extraction. Research mock runs advance explicitly on polling and are labelled mock; no research accuracy or CI is generated. There is no fabricated review history. Approval/correction history contains only actions actually taken in this session.

Demo mode never calls a model. Live review sessions may include advisory model suggestions if a backend model is configured; hosted calls follow the backend's project opt-in and budget settings. Live uploads use the backend validation, storage and processing API. The client-side PDF check is a usability check, not a security boundary.

## Design system

Original Qurylys styling: warm neutral surfaces, graphite-green navigation, restrained teal actions, quiet borders and compact document tables. No external brand assets are used.

Tokens are CSS variables in `src/app/globals.css`, with separate light and dark values:

| Token family                                               | Purpose                                          |
| ---------------------------------------------------------- | ------------------------------------------------ |
| `background`, `surface`, `surface-subtle`                  | workspace, cards, table headers                  |
| `foreground`, `muted`                                      | primary and secondary text                       |
| `primary`, `primary-hover`, `primary-foreground`, `accent` | actions, selected fields                         |
| `border`, `border-strong`, `ring`                          | dividers, controls, keyboard focus               |
| `info`, `success`, `warning`, `danger` with `*-bg`         | semantic statuses; labels always accompany color |
| `sidebar-*`, `pdf-bg`                                      | navigation and document stage                    |

Layout follows a 4/8 px rhythm (16/24/32/40 px major intervals), with optical exceptions for small badges, borders and icons. Standard radii: 4 px badges, 6 px controls, 8 px panels, 12 px dialogs. Body text is 13 px, page headings 30 px, table data 12 px. Amounts, dates and counters use tabular figures; machine-readable tool payloads use the system monospace stack.

`node scripts/check-contrast.mjs` checks 11 semantic text/surface pairs per theme against WCAG AA's 4.5:1 normal-text threshold. This checks token contrast, not a full accessibility audit. Reduced motion is respected. Tables scroll horizontally and the analyzer stacks on small screens.

### Fonts and glyph coverage

Noto Sans variable (weight 100–900), obtained from [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notosans), is self-hosted using `next/font/local`. No Google network request is needed at build or runtime. `public/fonts/OFL.txt` contains the SIL Open Font License.

The WOFF2 subset retains Latin, Cyrillic and Cyrillic Extended, combining marks, punctuation and currency symbols. Its actual Unicode cmap was checked for all 66 Russian upper/lowercase letters and all 18 Kazakh characters: **Әә Ғғ Ққ Ңң Өө Ұұ Үү Һһ Іі**. This is verified coverage, not reliance on a subset label. The sample PDF includes a glyph specimen. Its regular font is embedded in the PDF.

To regenerate the sample and repeat coverage checks (Python tools are development-only; not npm/runtime dependencies):

```sh
uv run --no-project --with reportlab --with fonttools --with brotli --with pypdfium2 --with pillow python scripts/generate-demo.py
```

The script also renders a PNG under `/private/tmp` for visual inspection.

### UI primitives

`components.json` configures shadcn/ui's New York conventions. The small source-owned Button, Dialog and Badge components are in `src/components/ui`: Radix Slot/Dialog, class-variance-authority variants and `cn` with clsx/tailwind-merge. No shadcn CLI is needed at runtime. Dialogs provide focus trapping, Escape dismissal, accessible titles and focus restoration.

## PDF choice and evidence geometry

`pdfjs-dist` is used directly rather than adding react-pdf: the shell only needs one canvas, document navigation and one evidence layer. This keeps the renderer wrapper small and gives explicit control of render-task cancellation, worker lifecycle, zoom and device pixel ratio. The worker is copied locally by `postinstall`; worker and renderer versions always match the lockfile. No CDN worker is used. The renderer is dynamically imported in a client effect to avoid server-side DOM dependencies.

The API evidence shape is `page_no` (1-based), `bbox: [x0,y0,x1,y1]`, `page_width`, `page_height` in PDF points; `/pages` supplies page dimensions. The analyzer adapts this to the existing viewer geometry utility. The origin is the displayed page's top-left; rotation has **already been applied**. `scalePdfBbox` uses:

```text
s = rendered CSS width / page width in PDF points
left = x0*s; top = y0*s; width = (x1-x0)*s; height = (y1-y0)*s
```

Do not invert Y, rotate again or multiply the overlay by devicePixelRatio. DPR applies only to the canvas backing store. Nonfinite, inverted, zero-sized or out-of-page geometry is rejected. Source actions select the evidence page, then scroll/focus the highlight after render. Current viewer limitations: canvas-only presentation (no selectable text layer, search or PDF annotations), one displayed page at a time, no OCR.

## API integration

`src/lib/api/client.ts` is the transport entry point. Project, document, page, field, review and job DTOs match the backend Pydantic schemas. Project/document lists follow opaque cursors until `next_cursor` is null; the UI receives the accumulated items. Fields unwrap `{extraction_run_id, fields}`. Mocks are imported only with the explicit flag; there is no fallback on errors.

Every live transport uses `apiFetch`, including research, chat, multipart uploads and
binary originals. It attaches the optional bearer header without changing multipart
boundaries or idempotency keys and rejects unexpected redirects. Tokens never appear
in document URLs. The Analyzer downloads the original once with authorization and
shares its Blob URL between PDF.js and the original-file link. Pending downloads abort
when leaving/changing the document; owned Blob URLs are revoked. Download failures
offer an explicit retry. This buffers the complete PDF (up to the upload limit) before
display. Mock fixture and uploaded object URLs receive no API credentials.

Uploads send multipart `file` and `doc_type`, with a UUID `Idempotency-Key` for each upload action. The 202 response seeds a TanStack Query job observer. The workspace displays live status, job failure details, and an analyzer link on completion. Reprocess uses the deterministic `rule` method and a separate idempotency key.

RFC 9457 errors retain title, detail, validation errors, request ID and duplicate document ID. Duplicate uploads link to the existing document; 413 and 415/422 show upload guidance. Reviews send `expected_seq`, optional `reason_code` and comment; conflicts refetch fields before the user retries. Current and candidate values come from the backend; null values display **Не найдено**. Decimal strings use NBSP thousands separators and comma decimals without passing through JS floating point.

Research is wired to the mounted research routes through the same-origin Next.js BFF, like Chat and document requests. Backend CORS is not required for browser access through Next. Other feature availability depends on the mounted backend routes.

## Structure

```text
src/app/                  App Router layouts, routes, error and not-found boundaries
src/components/           small workflow and shell components
src/components/ui/        source-owned shadcn-style primitives
src/lib/api/client.ts     typed live/mock boundary
src/lib/api/types.ts      DTOs and exhaustive status unions
src/lib/api/mocks/        synthetic in-memory fixtures and append-only reviews
src/lib/i18n.ts, kk.ts    matching Russian/Kazakh interface dictionaries
src/lib/ui-copy.ts        paired copy for review and research controls
src/lib/locale-store.ts   persisted locale, document language and tab synchronization
src/lib/bbox.ts           pure PDF-points-to-CSS-pixels geometry
src/lib/status.ts         exhaustive job badge mapping
public/                   original synthetic PDF, licensed font, generated worker
scripts/                  worker copy, PDF generation/glyph checks, contrast check
```

## Versions and verification

Exact direct versions and transitive resolution are recorded for review (`package.json` / `package-lock.json`); no git commit has been created. Registry stable tags were checked before installation on 2026-11-03.

| Package                      | Version |
| ---------------------------- | ------- |
| Next.js / eslint-config-next | 16.4.4  |
| React / React DOM            | 19.3.1  |
| Tailwind / PostCSS plugin    | 4.3.4   |
| TanStack Query               | 5.105.3 |
| lucide-react                 | 1.67.0  |
| PDF.js                       | 6.5.438 |
| Radix UI                     | 1.8.1   |
| TypeScript                   | 6.0.3   |
| ESLint                       | 9.39.5  |
| Vitest                       | 5.1.0   |

TypeScript 7.0.2 is the current stable tag, but typescript-eslint rejects its API; 6.0.3 is the latest compatible stable 6.x. ESLint 10.14.0 is current stable, but the Next config's import/react/a11y plugins declare peer support only through 9.x. The shell pins compatible ESLint 9.39.5; npm marks that branch unsupported. Revisit these two pins when the upstream lint ecosystem supports newer versions.

```sh
npm run lint
npm run typecheck
npm run test
npm run build
node scripts/check-contrast.mjs
npm audit --omit=dev
# With the production preview running on port 3101:
npm run smoke:http
```

Verified: lint exits 0 with no warnings; strict typecheck exits 0; Vitest passes 55 tests across 5 files; optimized Next build succeeds with all nine routes. Tests cover evidence geometry (including already-rotated pages, bounds, fractional scale and DPR independence), all eight job badges, immutable originals/append-only reviews, project isolation, no invented upload results and live transport failures/URLs.

Production dependency audit: zero vulnerabilities. Full development audit currently reports 16 moderate findings, propagated through lint dependencies from minimatch; npm proposes incompatible downgrades, which were not applied. This limitation should be revisited before upgrading the toolchain. The synthetic PDF was rendered and visually inspected. Browser automation was unavailable because the environment denied Chrome control; responsive layouts, PDF interactions and theme switching still need a real browser smoke check. The production HTTP smoke test passes 12 checks (eight pages, the 404 route, PDF, worker and font). HTTP route checks do not substitute for that browser check.

## Research Lab

Run the preview with `npm run dev -- --port 3101` (or `npm run start -- --port 3101` after build). Use `QURYLYS_API_URL=http://localhost:8001` and `NEXT_PUBLIC_USE_MOCKS=false`; restart Next after changing server variables; rebuild after changing mock mode.

- Experiment creation accepts the exact `ExperimentCreate` JSON contract, including reviewed prompt templates and output schemas. The server derives seeds; 60-bit JSON integers are preserved as strings where JavaScript would round them.
- Freeze asks for normalization/scoring hashes and an optional frozen final/synthetic dataset UUID. The manifest is read-only and contains model parameters, artifact hashes and seeds.
- Runs come from `GET /research/experiments/{id}/runs`, including CLI-created runs, with refresh/polling. A fresh browser needs no local run registry. Progress returns config/dataset IDs; a manually opened run from another config is blocked before rendering controls, calls or analysis.
- Final stays disabled when server-list prerequisites are unmet or the list is unavailable. For a pilot in the derivation chain, the explicit API-check action opens a confirmation: a successful check **creates** the final plan. Server refusal details are shown verbatim. Start is a separate confirmed action.
- The matrix scans every cursor page without raw output. The inspector independently paginates with `include_raw=true`; its condition/outcome filters apply to loaded pages (the backend also supports server filters).
- Call details display the returned prompt SHA-256, ledger token/cost totals over all attempts, and last recorded latency. Decimal costs remain strings; zero is distinct from missing. Unavailable measurements are shown as a dash, including mock fixtures. Raw output is rendered as escaped React text in a monospace drawer.
- `GET /research/runs/{id}/analysis` loads persisted, server-verified exports only. Results separate contract/BoQ strata and ALL/EXCL_INFRA, offer field/family selectors, retain exact CSV strings and blank cells, and include provenance plus the full escaped JSON snapshot. Pilot results stay explicitly non-confirmatory. The UI never pools strata, computes inference, or derives accuracy from `outcome=ok`. Only `404 analysis-not-found` is treated as no saved analysis; export-integrity errors, stale routes, authentication and network failures remain errors with retry.

Explicit synthetic integration check (requires the current API and PostgreSQL):

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:research
```

This creates a fresh synthetic pilot dataset/config/run, executes only that run inline with
production `DefaultMock` (empty answers), scores it and persists a non-confirmatory analysis.
It checks real HTTP discovery/progress/results/ledger/CORS and compares every served analysis
row with the actual CSV exports under `web/.smoke/`. It performs no freeze, hosted calls,
model downloads or backend source edits. Results are software plumbing evidence, not model
accuracy or Celery/browser validation. Evidence: `.smoke/research-api-smoke.json`.
Mock mode exposes its in-memory run list but returns no invented analysis.

Earlier research verification remains recorded in [RESEARCH-SMOKE.md](./RESEARCH-SMOKE.md);
its historical missing-endpoint and proxy limitations have been superseded by the current API.


## AI Assistant

Preview: `QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run dev -- --port 3101`.
For production, build with `NEXT_PUBLIC_USE_MOCKS=false`, then set server variables when starting Next with `npm run start -- --port 3101`.

`api.chat` sends `{message, conversation_id}` to `POST /api/v1/projects/{id}/chat`.
The TanStack mutation does not retry automatically. Enter sends, Shift+Enter inserts a newline,
and IME composition does not submit. Messages are limited to the backend's 4,000 characters.
Each project conversation stays in memory and resets when switching projects/reloading. The
backend currently processes each question independently; `conversation_id` groups the trace,
not a server-side message history. The composer explains this limitation.

Each answer shows the public model text, citation chips, amber warning notices, model/usage,
and its own collapsed operation timeline. `calculate_boq_line` is labelled
“Детерминированный расчёт”; other answer text is labelled “Текст модели”. Only the public
response fields are rendered. Private reasoning fields are ignored, and reasoning tags are
removed from answer text as defense in depth. Tool arguments are escaped, pretty-printed JSON.

Document chips navigate to `/analyzer?document=…&page=…&bbox=…`. Coordinates remain PDF points;
the existing overlay uses the selected page's real dimensions from `/documents/{id}/pages`.
No A4 dimensions or normalized geometry are invented. Missing geometry still allows document
and page navigation. Norm chips open a keyboard-accessible Radix popover with clause ID and title.

RFC 9457 problems map by HTTP status and type: 503 `model-not-configured` shows the setup card,
429 `budget-exceeded` shows the budget notice, and 503 `model-unavailable` offers an explicit
retry. Any returned partial `tool_trace` remains attached to the failed turn. Other HTTP/network
failures stay generic. The setup link serves a bundled copy of the repository's
`docs/DEV_SETUP.md` at `/docs/DEV_SETUP.md`; refresh `public/docs/DEV_SETUP.md` when that source changes.

`NEXT_PUBLIC_USE_MOCKS=true` uses the same answer schema, labels its fixtures synthetic, reports
zero model calls/cost, and never substitutes data on a failed live request.

With the real backend and preview running, `npm run smoke:chat` POSTs to the live endpoint and
renders the actual problem through the setup component. It also checks CORS preflight and
preview/setup-doc availability. This is a component-render/HTTP smoke, not browser interaction.
See [CHAT-SMOKE.md](./CHAT-SMOKE.md) for measured results and limitations.

## Project validation

`Проверить проект` calls `POST /api/v1/projects/{id}/validate`; refresh and review use
`GET /projects/{id}/findings`, `GET /findings/{id}` and `PATCH /findings/{id}`.
The first findings page selects the run; remaining pages explicitly send its `run_id`.
A review sends `expected_version`, a permitted target status and an optional comment
(up to 2,000 characters). A 409 refreshes both detail and project findings without
replaying the decision. Re-run validation after changing extracted values.

Mock validation explicitly replays its synthetic fixture. Uploaded mock PDFs stay
unprocessed and do not produce findings. Mock review history contains only actions
taken in the current session; prior snapshots are preserved.

Explicit integration check (creates a synthetic-only project in the local database):

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:validation
```

This normally requires the Celery worker. If it is unavailable, the optional
`WEB_VALIDATION_SMOKE_INLINE=true` runs only the jobs created by the check via the
existing backend `run_job` function and real deterministic runner. It uses the existing
`backend/.venv`, copies the same fixture bytes under `web/.smoke-storage/`, puts scratch
files under `web/.smoke/`, and disables Python bytecode writes. It does not edit backend
files, consume unrelated queued jobs, download models or call an LLM. All validation,
review and conflict checks still use the real HTTP API. Evidence is written to
`.smoke/validation-api-smoke.json`.

Validation iteration: 228 unit/contract/render tests passed across 14 files; lint,
typecheck and production build passed. The real validation smoke passed with inline
processing; the ordinary worker attempt remained QUEUED without attempts for 45 seconds.
The production HTTP smoke passed all 12 checks and both contrast themes passed.
Browser interaction/visual verification was unavailable because computer access to
Chrome was denied. A concurrent backend validation/review race was reproduced and
reported in `.orchestrator/codex_reports/` at the repository root.

## BoQ Analyzer smoke

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  WEB_BOQ_SMOKE_INLINE=true npm run smoke:boq
```

This creates a local synthetic project and uploads only the repository's RU grid and
KZ split-row BoQ fixtures. It checks the real line DTOs against their golden strings,
renders the returned rows, and verifies cell/page source geometry and parse flags.
Inline mode runs only these newly created jobs through the existing deterministic
`PymupdfPipelineRunner`, with byte-identical originals and scratch files under `web/`.
It does not verify Celery delivery. Omit `WEB_BOQ_SMOKE_INLINE` to wait for the worker.
No backend files, models or external services are used. Evidence is written to
`.smoke/boq-api-smoke.json`. This is HTTP/component QA; browser interactions remain
unverified when Chrome computer access is denied.

## Document job cancellation smoke

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  WEB_JOBS_SMOKE_INLINE=true npm run smoke:jobs
```

Creates a synthetic project and uploads only `public/demo-contract.pdf`. All upload,
cancel, read, reprocess, conflict and CORS checks use real HTTP on port 8001. The
explicit inline runner uses the existing backend Python environment and the real
`PymupdfPipelineRunner` for only these new synthetic job IDs. A local file gate pauses
the runner before processing so HTTP cancellation can be verified during PROCESSING.
The check then verifies cooperative cancellation, a fresh completed reprocessing job,
seven actual extracted fields, newest-first job history, terminal 409 responses and
byte-identical original download. Input copies, gates and scratch files stay under
`web/`, and Python bytecode writes are disabled. No models or external services are
used; backend source files and shared server settings remain unchanged. This does
not verify Celery delivery or browser interaction. Evidence is saved to
`.smoke/jobs-api-smoke.json`.

## Authentication/original smoke

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  npm run smoke:auth
```

Use the matching local token if the running server requires one. This check creates a
synthetic project and uploads only `public/demo-contract.pdf`; it never calls a model
or waits for worker processing. Real HTTP checks cover upload, byte-identical original,
research listing and an Authorization CORS preflight. A separate Python process uses
the existing backend environment and production ASGI app with an in-process synthetic
token to verify missing/wrong/valid credentials on project, research and PDF routes.
The shared server configuration and backend files remain unchanged. Evidence is saved
to `.smoke/auth-api-smoke.json`. These are transport/ASGI checks, not browser interaction
or a claim that the shared server has authentication enabled.

## Review sessions

Validation links to `/reviews?project=…`. `POST /projects/{id}/reviews` runs to the
first human pause or report; `GET /reviews/{id}` restores its checkpoint and
`POST /reviews/{id}/resume` sends one explicit decision with the displayed finding
ID/version. Bookmark the project/session URL to restore a live session after reload.
There is no session-list API. Unknown or expired IDs remain errors. A running API
without these routes shows a restart/update hint and never substitutes mock results.

Corrections select an actually linked field and use its real type/current value;
structured party/deadline inputs reuse the Analyzer editor. Corrected values stay
strings, limited to the backend's 500 characters. The client checks the latest
validation run, finding version and displayed field review sequence immediately
before correcting. Each correction sends `expected_field_seq` from the pending
finding's `field_seqs[field_id]` checkpoint, including zero. A newer field version
never replaces this checkpoint. Changed fields and older saved sessions without
sequence metadata disable correction and explain how to start a fresh session;
confirmation/dismissal remain available. **This preflight is not atomic.** The current
backend also enforces the sequence and rejects superseded findings in its write
transaction. Confirmation/dismissal
use the backend's finding-version check. Every resume error refreshes session and
project data; decisions are never automatically replayed.

Start and resume share a synchronous action guard. Rapid clicks or submit events
cannot issue duplicate POSTs before React renders disabled controls. The session
panel exposes its busy state and remains locked through project-data refresh and,
after a failed resume, checkpoint reconciliation. A failed checkpoint read hides
the decision form until an explicit successful refresh. A confirmed POST receipt
stays successful when refreshing related queries fails.

Navigating to another project/session unmounts the old controller. Its pending
request can still populate the original session cache, but cannot navigate back
over the current page. A start receipt also exposes a session link while router
navigation is pending and prevents starting the same active workflow again.
There is no server-side start idempotency or session-list API: an explicit retry
after a lost start response can still create another session.

`npm test -- src/components/review-session-lifecycle.test.ts` mounts React in jsdom
and checks rapid events, deferred requests/refreshes, project/session navigation,
success versus refresh errors, reconciliation and RU/KK changes. API calls and
router navigation are stubbed; browser focus, keyboard and layout need separate QA.

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:review-start
```

This focused HTTP check creates two empty synthetic projects, starts isolated
sessions, restores their persisted receipts and verifies that a terminal-session
decision returns 409 without modifying the checkpoint. It records whether the
running schema exposes `expected_field_seq`, without claiming correction coverage.
No uploads, workers or model analysis are involved. Evidence:
`.smoke/review-start-api-smoke.json`. The broader `smoke:reviews` below separately
requires the current correction schema and exercises pending decisions.

Model suggestions are labelled advisory, with their own real evidence links, and
never preselect a decision or correction. History includes applied and rejected
server decisions. Incomplete/truncated reports remain warnings, and the raw server
report is available as escaped JSON (reasoning tags in model text are removed for
display; the server snapshot is unchanged). Demo sessions replay only their synthetic
finding and session actions; no processing, model result or prior review is invented.
The demo finding has no linked field, so its available actions are confirm/dismiss.

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  WEB_REVIEW_SMOKE_INLINE=true npm run smoke:reviews
```

This creates synthetic contract/BoQ and empty projects, verifies sources, rejected
stale versions, mandatory correction sequences (422 without advancing the session),
competing field reviews (409 preserving the competing value), append-only corrections,
checkpoint restoration and final reports. Ordinary HTTP mode first verifies that
the running API exposes `expected_field_seq`; an outdated process fails explicitly.
Inline processing has the same limitations as the validation smoke: no Celery
verification, no backend edits, scratch files only under `web/`. If a shared worker
already claimed an upload, inline mode waits for it, then uses the production job
service to create a new unpublished reprocess job for that synthetic document and
executes the real deterministic runner. It preserves earlier snapshots. The shared server
must expose the review routes and have no chat model configured for this check.

If the HTTP server is stale, the explicit `WEB_REVIEW_SMOKE_ASGI=true` test-only
option exercises review requests through the current production FastAPI app in
fresh Python TestClient processes, using real PostgreSQL checkpoints. Document
upload/reads still use HTTP on 8001. It asserts that no chat model is configured.
This is **ASGI/database evidence, not successful HTTP delivery of `/reviews`** and
is never a frontend fallback. Evidence: `.smoke/review-api-smoke.json`.

The separate `scripts/review-defects.py` is an explicit regression check of a synthetic
smoke project only. It sends the checkpoint sequence and requires 409 for both competing
field reviews and superseded findings, with unchanged effective values/history. It uses
the production ASGI app, writes `.smoke/review-regression.json`, and is not part of `npm test`.

## Analyzer links between projects

`/analyzer?document=…` resolves the document detail first and uses its `project_id`
for the document selector and active workspace. A page reload, a citation or a duplicate
upload link can therefore open a document from a different project. Pending/failed
detail lookups never display another project's selector. The requested document stays
selectable if the cached project list predates its upload; list failures offer retry
without hiding a valid document. Existing page/bbox/field citation parameters are retained.

Read-only HTTP/component check against an existing synthetic review-smoke project:

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  WEB_ANALYZER_SMOKE_PROJECT=<synthetic-review-smoke-project-id> npm run smoke:analyzer
```

Use a project created by `smoke:reviews`; its ID is recorded in
`.smoke/review-api-smoke.json`. The check requires the exact synthetic project name,
description and fixture filenames, and another existing project. It reads the real
API DTOs, renders AnalyzerPage with a different active project, and checks both
contract/BoQ selectors and document identity. It does not upload, enqueue work,
write database data, call models or verify browser effects/PDF rendering. Evidence:
`.smoke/analyzer-api-smoke.json`. The ordinary unit suite covers pending/error/empty-ID
states, stale lists, ordinary navigation and citation geometry.

## PDF navigation and render lifecycle

Manual paging and keyboard focus survive query refreshes and RU/KK switches, even
when equivalent evidence arrives as a new object. Deliberately selecting a source
again returns to it; both contract fields and BoQ source buttons carry a selection
revision. Source values still determine navigation for new citation geometry.

The canvas stays hidden and the stage remains busy until the current original,
page, zoom and container-size render finishes. Cancelled results cannot mark a
newer render complete. A new original owns fresh viewer state; retries discard the
failed load. This prevents a previous page's pixels being shown with a new label
or evidence overlay.

`npm test -- src/components/pdf-viewer.test.ts` mounts React in jsdom and exercises
navigation, focus, RU/KK changes, intentional source reselection, delayed/cancelled
loads and renders, original changes and retry. PDF.js/canvas/ResizeObserver are
stubbed: this verifies React effects and DOM state, not real PDF pixels, worker
execution, resize measurement or a full browser/keyboard accessibility audit.

## PDF upload lifecycle

One file selection owns one upload action. The project and document type are
captured before reading the PDF header; the picker, drop target and type selector
stay disabled through local validation, the request and cache refresh. A synchronous
guard also ignores repeated picker/drop events before React renders the busy state.
Empty files, non-PDF extensions/signatures and files over 25 MiB never reach the API.
Local read failures display a RU/KK message and allow selecting the file again.
The backend still validates the complete PDF and detects duplicates.

Navigating to another project resets the form and receipt. It discards a file still
being read locally. An already sent request can finish in its original project and
refreshes that project's documents; its receipt cannot appear in the new workspace.
Uploads are never automatically retried. A server duplicate response retains its
link to the existing document, and the user can explicitly choose another file.

`npm test -- src/components/upload-dropzone.test.ts` mounts React in jsdom and
exercises deferred header reads and requests, rapid picker/drop events, navigation,
locale changes, read errors, size/signature checks and server errors. Transport and
job display are stubbed in this suite; `npm run smoke:auth` separately verifies a
real synthetic PDF upload and byte-identical original download on port 8001. These
checks do not establish native file-dialog, browser drag/drop or worker behavior.

## Analyzer field decisions

Opening a correction captures the displayed value, type and review sequence. An
equivalent refresh or RU/KK switch preserves the draft, reason and comment. A
newer sequence/value/type or a server 409 blocks submission and leaves the draft
in the editor for copying; closing discards it. Reopen after checking the current
field to start a new correction. The original sequence, including zero, is sent
as `expected_seq`; the client never silently rebases a draft onto newer data.

Approve, correct and reject share a synchronous request guard and explicitly
disable automatic retries. Inputs and decision controls stay locked until the
request and cache refresh settle. Closing a pending dialog cannot reset its
request or reopen another draft; document/field navigation creates separate form
state and an old receipt only refreshes the original document. An already approved
field displays a disabled approval button; correction and rejection remain available.

`npm test -- src/components/field-card.test.ts` mounts the real Radix dialog in
jsdom and covers version conflicts, exact decimals, structured party drafts,
rapid events, delayed requests/cache refreshes, navigation and both locales.
Its API is stubbed, so it does not establish real browser focus/layout behavior.

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:field-reviews
```

This explicit smoke creates one synthetic project, uploads only the local demo PDF,
waits up to 30 seconds for the ordinary worker, then exercises real field-review
HTTP requests. It verifies stale 409 rejection, append-only corrections, exact
decimal strings and repeated approval retaining the corrected value. Evidence is
written before the final invariant assertion to `.smoke/field-reviews-api-smoke.json`.
It uses no inline runner, model calls, external service or backend edits. A backend
failure remains a failed smoke; this check is separate from the frontend unit gates.


## Paginated Analyzer field history

The history summary counts all decisions using the displayed `review_seq`, rather
than the newest 20 embedded events. Complete embedded histories need no extra
request. Expanding a truncated history reads the first 50 events from
`GET /documents/{id}/fields/{field_id}/reviews`; a labelled button requests older
cursor pages. The UI shows newest decisions first, their real sequence numbers,
and how many events have been loaded. Demo mode uses only decisions taken in the
current session and applies the same 20/50 limits.

Document, field and displayed sequence own the history cache. New decisions start
a new snapshot; late responses cannot populate another document/version. Events
newer than the displayed sequence are excluded until the field refreshes. A locale
switch or collapse/reopen preserves already loaded pages. Failed requests retain
visible events and offer an explicit retry; incomplete or invalid pagination never
claims an empty or complete history. Dates and exact decimal corrections use the
selected locale, and comments remain escaped source data.

`npm test -- src/components/field-review-history.test.ts src/lib/api/field-history.test.ts`
checks mounted React behavior and transport/mock pagination. API calls are stubbed
in the mounted suite; native browser layout, keyboard and PDF behavior require
separate browser QA.

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:field-history
```

This explicit smoke creates one synthetic project, uploads `public/demo-contract.pdf`
and waits for the ordinary worker. It appends 55 actual corrections, verifies the
20-event inline cap and both 50-event HTTP pages, appends another correction between
page reads, and checks stable older-page cursors, exact decimal strings and immutable
predictions. Evidence: `.smoke/field-history-api-smoke.json`. No inline runner, explicit
model request, external service or backend source edit is used. It checks HTTP and
worker output, not browser interactions.

## Project creation lifecycle

One submit owns one project POST. A synchronous guard ignores repeated submit
or cancel events before React renders the pending state. Inputs, dismiss controls,
Escape and outside dismissal stay locked through the request and list refresh;
the form exposes its busy state. RU/KK switches preserve the pending or failed draft.
Failures keep the draft for an explicit retry; closing and deliberately reopening
starts a fresh form. Project creation never retries automatically.

A successful response immediately populates the project detail and list caches.
The form then refreshes the list, retains the created project if an older response
omits it, and preserves a fresher server row when present. A list-refresh failure
cannot turn the confirmed POST into a retryable creation error. Completion after
navigation still updates caches but cannot switch the active workspace or close
a different dialog.

`npm test -- src/components/project-dialog.test.ts` mounts React and the real Radix
dialog in jsdom; it verifies repeated events, dismissal, delayed requests/refresh,
errors, navigation, input validation and both locales with a stubbed API. Native
browser focus, layout and keyboard behavior require separate browser verification.

```sh
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run smoke:projects
```

This creates one synthetic bilingual project, reads it back through detail/list
endpoints, checks its empty documents and verifies real 422 validation at name and
description limits. No documents, workers, models or external services are used.
Evidence: `.smoke/projects-api-smoke.json`. This is an HTTP transport check.

## Shared status communication

`StatusBadge`, `StatusPill` and decorative `StatusDot` share six semantic token pairs
in `globals.css`: success, info, warning, danger, neutral and muted/cancelled.
Every badge includes a distinct glyph and a visible RU/KK label. Processing glyphs
and summary dots animate gently; the global reduced-motion override disables both.
Method pills identify rule/OCR/LLM/VLM without implying correctness. Human decisions
remain separate from automatic validation, and a rejected value is not labelled as
an extraction miss. Source cues and source navigation use the same geometry check;
a located source means coordinates exist, not that the extracted value is correct.

Project summaries count the latest job from each listed document’s `latest_job`
aggregate. Older API responses without this property reuse the legacy row query
caches and live updates. Pending/failed legacy reads have an explicit unknown bucket;
they never become successful jobs or documents with no jobs. Validation summaries
use the API's full-run `counts.by_status`, rather than the currently loaded findings.
Research summaries use disjoint execution/outcome buckets, including terminal calls
without a recorded outcome. “Response matches schema” is not an accuracy measure.
Legends show non-zero buckets initially; a native button with `aria-expanded` and
`aria-controls` reveals zero buckets. The segmented bar always keeps the same counts.
An empty summary retains its explicit message. New API outcome/status buckets remain
visible with a neutral fallback label and their actual count.

Interface enum labels use shared RU/KK vocabulary with own-property checks and safe
fallbacks. This covers document language/type, methods, field/review states, findings,
BoQ metadata, research conditions/variants/kinds, call facts and assistant outcomes.
Condition and variant selectors retain the original API codes as option values;
locale changes do not rewrite filters. Source text, comments, IDs, rule IDs, numeric
strings and raw JSON/model output inspectors remain unchanged.

```sh
npm run check:contrast
WEB_STATUS_EVIDENCE=true npm test -- src/components/status-design.test.ts src/components/status-evidence.test.ts
```

The contrast script checks 34 text/background pairs in each theme. The opt-in
preview writes 24 jsdom DOM snapshots of the real components to
`.smoke/status-design/`: workspace, analyzer field cards, validation, research and
feedback plus a compact summary × RU/KK × light/dark, with a `manifest.json`.
Workspace fixtures include unknown language/document-type values.
These are explicitly synthetic
fixtures and HTML/DOM evidence, not browser screenshots or pixel/layout verification.
Use browser screenshots, narrow-screen and keyboard QA when browser access is available.
The mounted status tests verify live cache updates, unknown/error buckets, geometry,
labels, glyphs and locale changes without introducing another job poll.

The read-only `smoke:analyzer` command above also renders the new project summary
from real job DTOs, checks its counts and verifies field method/source cues. It uses
only the identified existing synthetic smoke project and does not upload or run models.

## Validation action lifecycle

Validation runs and finding decisions share a per-project mutation lock. Rapid
events are checked against React Query's synchronous mutation cache before another
POST/PATCH can start; pending renders also disable the controls. The lock survives
navigation and prevents a rerun from superseding a decision still being saved.
Finding dialogs stay open through saving and the findings refresh, including
Escape, outside clicks and the close button. Locale changes preserve the operation.

Neither operation retries automatically. After every validation attempt the client
reads authoritative findings, including when a response is lost after commit.
Failed finding saves refresh the detail, history and summary counts before allowing
another decision. A confirmed PATCH cancels older detail reads and caches the actual
receipt; a subsequent list-read failure cannot turn it into a failed save.
RU/KK notices explain uncertain outcomes separately from definite API rejections.

```sh
npm test -- src/components/validation-actions.test.ts
QURYLYS_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false \
  WEB_VALIDATION_ACTIONS_SMOKE_PROJECT=<existing-validation-smoke-project-id> \
  npm run smoke:validation-actions
```

The mounted jsdom smoke requires the project created by `smoke:validation`, checks
its exact synthetic name/description and two fixture filenames before any mutation,
then creates a new validation run and one finding decision through the real API.
It simulates loss of the PATCH response after a real commit and verifies the new
detail/version/history, refreshed list and RU/KK notices. It uploads no documents
and calls no models. Evidence: `.smoke/validation-actions-api-smoke.json`.

`WEB_STATUS_EVIDENCE=true npm test -- src/components/validation-actions.test.ts`
also writes eight synthetic mounted DOM snapshots under `.smoke/validation-actions/`:
`saving` and `uncertain` × RU/KK × light/dark. These supplement the status previews;
they do not verify native focus, layout, wrapping or pixels in a browser.


## Project document list and indexing

The current API's `latest_job` snapshot supplies row badges and summary counts with
no per-document jobs/history GETs. Explicit `null` means no job; only an omitted
property uses the older jobs endpoints. The workspace polls its paginated document
collection once every two seconds while any job is PENDING/QUEUED/PROCESSING/RETRYING
or any index is pending, including extraction's terminal-to-indexing transition.
Each poll follows the API's 50-item cursors: one project refresh can require multiple
HTTP pages. Poll errors preserve rows and expose retry. The upload receipt observes
this same aggregate when available, rather than starting an additional job timer.

Index badges distinguish indexing, indexed, not indexed, failed and unknown states
in RU/KK. Indexing is separate from extraction success: the assistant may not yet
find a processed document. Full job details and cancellation load only after an
explicit action; cancellation and reprocessing refresh matching project caches.
This does not invent attempts, error details or cancellation flags from the compact
snapshot. Old APIs and standalone Analyzer keep their existing job polling.

Lists of more than 100 documents use measured row virtualization, pinned
`@tanstack/react-virtual`, sticky headers, semantic table rows and absolute ARIA row
indices. A labelled page-mode toggle exposes every document in groups of 50 for
keyboard/screen-reader navigation and browser find. Locale switches preserve the
current page; project navigation resets it. Job controls sit outside the virtual
rows, receive focus when opened and return it on close. This change virtualizes the
project document table; other screens retain their existing pagination.

```sh
npm test -- src/components/documents-list.test.ts src/lib/jobs.test.ts
WEB_STATUS_EVIDENCE=true npm test -- src/components/documents-list.test.ts
NEXT_PUBLIC_USE_MOCKS=false WEB_SMOKE_URL=http://127.0.0.1:3121 \
  WEB_DOCUMENTS_SMOKE_PROJECT=<existing-project-id> npm run smoke:documents
```

For the smoke, first build live mode and start Next on the chosen localhost URL
with `QURYLYS_API_URL=http://localhost:8001`. Use an existing project with 1–100
finished documents and terminal indexing. The smoke reads the aggregate and actual
job histories, mounts the list through the real BFF and checks that the mount
issues no per-document job requests. It writes four RU/KK light/dark DOM artifacts
and axe results under `.smoke/documents-live/`. It changes no data, uploads nothing
and calls no models. Color contrast is excluded from jsdom axe; run
`npm run check:contrast` separately. Synthetic 205-row virtualization DOM previews
are stored under `.smoke/documents-table/` with the evidence flag. These artifacts
verify DOM behavior, not browser layout, pixels, native scrolling or focus.

### Public-document coverage messages (local, read-only)

The analyzer/upload/job panels translate exact safe stage codes `table_page_cap` and
`scanned_table_unsupported`. A partial job without a recognized code shows an explicit
unspecified-coverage message. The current API may sanitize every stage error to `stage_failed`;
concrete reasons require backend allowlisting, not parsing native error text or inferring from timings.
BoQ `numeric_out_of_range` and `multi_value_cell` flags are localized, including field-qualified
variants next to the affected numeric value. Raw cell text and source links remain available.
An optional `doc_subtype` field displays `supplementary_agreement` / `contract` in RU/KK using
its current reviewed value; missing/null/unknown values do not imply a supplementary agreement.

To verify an existing partial job through the running BFF without creating or reprocessing documents:

```sh
WEB_SMOKE_URL=http://127.0.0.1:3100 WEB_COVERAGE_JOB_ID=<existing-partial-job-id> \
  npx vitest run --config vitest.coverage-smoke.config.mts
```

This checks GET transport and server-rendered RU/KK components. It does not verify browser layout,
PDF pixels, extraction correctness or the availability of newer backend reason codes.

### Read-only public-corpus UI check

With the existing local corpus and stack available, run
`WEB_SMOKE_URL=http://127.0.0.1:3100 npm run smoke:real-docs-ui`.
The check reads `var/real_docs/API_STATE.reprocess4.json` for existing IDs, then uses
GET requests through the BFF. It renders current BoQ metadata and exercises validation
pagination and direct finding links in RU/KK using jsdom. It never uploads, reprocesses,
validates, changes reviews or calls models. Logs contain only counts and run IDs.
It is a source-component integration check, not browser layout or PDF pixel acceptance.
Exact decimal strings use `decimal.ts`; numeric UI counters use `number-format.ts` so
both languages display NBSP thousands grouping and a decimal comma independently of
browser `kk-KZ` ICU defaults. Machine JSON and export values retain their original format.

The same opt-in real-corpus command also mounts the analyzer with current page dimensions
and a simulated PDF.js renderer to check source selection, zoom-control focus and repeated
selection in both languages. These checks do not render or verify real PDF pixels.

Product annotation evidence acceptance (local synthetic data only):

After the synthetic setup, a GET-only task navigation check reuses its two tasks
and checks that cached navigation resets the document language filter in RU/KK.
It also checks arrow/Home/End tab focus, one tab stop, and retention of the active
form/filter until explicit tab activation:
`WEB_SMOKE_URL=http://127.0.0.1:3100 npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-task-navigation-live.test.ts`.
It writes no assignments, labels or scores. DOM rendering does not verify native
browser layout or keyboard behavior.

```sh
WEB_SMOKE_URL=http://127.0.0.1:3100 npm run smoke:annotation
```

Requires the existing real BFF/backend on 3100/8001 and a running rule-processing
worker. Each invocation appends a new synthetic project, one contract PDF and two
blind A/B tasks. It verifies absent system hints, real incomplete-submission 422
responses, submitted labels and disputes, then mounts the RU/KK adjudication UI in
jsdom and verifies that choosing B persists B's evidence through the actual BFF.
State is recorded under `.smoke/annotation-synthetic-state.json`. The differing
labels/spans/boxes are deliberate transport fixtures, not independent gold or
accuracy measurements. It calls no models and does not edit real-corpus tasks.
This does not verify mobile layout, native keyboard behavior or PDF pixels.

The annotation smoke also creates two fresh blind tasks on that synthetic document
and mounts the RU/KK workspace. It checks that pending draft saves lock field,
comment and evidence edits, then unlock and return the selected source unchanged
through the real API. PDF selection is simulated; this is not PDF pixel acceptance.

The same smoke checks metrics navigation and refresh in RU/KK using four additional
empty blind tasks on the synthetic document. Two stored calculations per language
verify the latest score replaces the earlier one and does not follow navigation
to an unscored task. No labels are invented; scored unit counts remain zero.
To run only this flow after the synthetic fixture has been prepared:

```sh
WEB_SMOKE_URL=http://127.0.0.1:3100 npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-metrics-live.test.ts
```

The annotation smoke also uploads one synthetic BoQ PDF and creates two blind draft
tasks. In RU/KK it removes the active unsaved row, checks focus returns to Add line,
clicks the simulated PDF with no active field, reuses the row key, then verifies via
real form GET that the replacement has no inherited evidence. These partial drafts
are transport fixtures, not gold or accuracy evidence. Standalone rerun after fixture
setup:

```sh
WEB_SMOKE_URL=http://127.0.0.1:3100 node scripts/annotation-boq-setup.mjs
WEB_SMOKE_URL=http://127.0.0.1:3100 npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-boq-live.test.ts
```

The dispute-refresh smoke adds two blind tasks and four synthetic submissions on
the existing synthetic PDF. It injects read failures in the client, retains the
unsaved rationale/focus/evidence, fences submission until successful GET, and
checks that each confirmed adjudication stays locked even if its list refresh
fails. Two real decisions are appended; no model calls or accuracy claim.
Standalone run after the synthetic fixture has been prepared:

```sh
WEB_SMOKE_URL=http://127.0.0.1:3100 npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-disputes-refresh-live.test.ts
```

Task detail refresh acceptance reuses the existing synthetic task fixtures without
creating documents, assignments, labels or scores. It injects client-side 503/403
responses and checks preserved draft name/filter/focus, disabled assignments,
access refusal through a failed retry, and successful real-BFF GET recovery in RU/KK:

```sh
npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-task-refresh-live.test.ts
```

This mounts source components in jsdom; compiled browser/mobile acceptance remains separate.

Evidence-control acceptance adds two blind synthetic tasks on the existing fixture
PDF. It focuses another field's flag/comment, selects a simulated PDF region and
checks via real BFF form GET that the earlier field keeps its original box while
the selected field receives the new box. No models, corpus processing or scores.

```sh
npx vitest run --config vitest.annotation-smoke.config.mts scripts/annotation-control-live.test.ts
```

These deliberate synthetic draft labels test transport and focus ownership, not accuracy.

Real-corpus finding-row smoke pins BoQ GET to the extraction generation recorded
in the validation input manifest. It verifies historical row labels; it does not
assert that old finding line IDs still exist in the latest analyzer extraction.

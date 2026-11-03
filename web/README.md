# Qurylys AI web

A local, single-user construction document review workspace. Russian is the default interface language. All interface copy is in `src/lib/i18n.ts`; the dictionary is ready for a Kazakh locale. There is no authentication: do not expose this MVP publicly.

## Run

Use Node.js 24+ and npm (verified with Node 24.22.2 / npm 11.19.1).

```sh
cd web
cp .env.example .env.local
npm ci
npm run dev -- --port 3101
```

Open http://localhost:3101. `.env.example` connects to the real backend. To keep synthetic demo data available, set `NEXT_PUBLIC_USE_MOCKS=true`. Live configuration:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8001
NEXT_PUBLIC_USE_MOCKS=false
```

Public environment variables are compiled into the browser bundle: rebuild after changing them. Do not put secrets in these variables. Production preview: `npm run build && npm start`. No backend is needed in demo mode. Live request errors remain errors; there is no silent fallback to mocks.

## Implemented workflows

- Responsive navigation, project switcher, persisted light/dark theme, keyboard focus indicators, mobile navigation, accessible Radix dialogs and explicit loading/error/empty states.
- Project creation, searchable project table, workspace and PDF dropzone (25 MiB limit and PDF header check), original-file access and all eight processing states. Jobs poll `/jobs/{id}` with exponential backoff from 1 to 30 seconds and stop at COMPLETED, PARTIALLY_COMPLETED, FAILED or CANCELLED.
- PDF/field split view, page navigation, zoom, source overlays, rule/OCR/LLM/VLM method styles, validation states, approval and reason-required corrections. Original extracted values stay immutable; corrections and approvals append to review history.
- Findings grouped into all five categories with severity, provenance, affected fields and source links. Differences between contract and BoQ are not automatically errors.
- Project-isolated assistant conversation using the real chat API, with per-answer citations, warnings, usage and collapsible tool timelines. No chain-of-thought is displayed.
- Research Lab uses the research API for experiment creation/freeze, pilot/final run creation, progress, cursor-paginated calls and start/pause/resume/cancel. Config statuses (draft/frozen/superseded) and run kinds/statuses are separate. The matrix counts all planned call pages, including model and infrastructure failures. Analysis results remain empty until the API exposes them.

## Demo boundaries

Every screen displays **Demo data** in the shared top bar when `NEXT_PUBLIC_USE_MOCKS=true`. The fixture project, PDF, extracted values, validation finding and assistant answer are explicitly synthetic. No model, OCR or processing service is called. The PDF has a prominent synthetic-data notice and its source generation script is included.

Mock changes live only in browser memory and reset on reload. Uploaded originals use object URLs and remain in memory until the page unloads; they are never sent to a server in demo mode. Uploads stay QUEUED with no extracted fields. Research mock runs advance explicitly on polling and are labelled mock; no research accuracy or CI is generated. There is no fabricated review history. Approval/correction history contains only actions actually taken in this session.

Hosted model calls are disabled. Live uploads use the backend validation, storage and processing API. The client-side PDF check is a usability check, not a security boundary.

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

Uploads send multipart `file` and `doc_type`, with a UUID `Idempotency-Key` for each upload action. The 202 response seeds a TanStack Query job observer. The workspace displays live status, job failure details, and an analyzer link on completion. Reprocess uses the deterministic `rule` method and a separate idempotency key.

RFC 9457 errors retain title, detail, validation errors, request ID and duplicate document ID. Duplicate uploads link to the existing document; 413 and 415/422 show upload guidance. Reviews send `expected_seq`, optional `reason_code` and comment; conflicts refetch fields before the user retries. Current and candidate values come from the backend; null values display **Не найдено**. Decimal strings use NBSP thousands separators and comma decimals without passing through JS floating point.

Research is wired to the mounted research routes. All browser API requests, including Research and Chat, go directly to `NEXT_PUBLIC_API_URL` (default `http://localhost:8001`) with backend CORS. There are no Next.js API rewrites. The backend allows `http://localhost:3101`, `http://localhost:3100` and `http://localhost:3000`. Other feature availability depends on the mounted backend routes.

## Structure

```text
src/app/                  App Router layouts, routes, error and not-found boundaries
src/components/           small workflow and shell components
src/components/ui/        source-owned shadcn-style primitives
src/lib/api/client.ts     typed live/mock boundary
src/lib/api/types.ts      DTOs and exhaustive status unions
src/lib/api/mocks/        synthetic in-memory fixtures and append-only reviews
src/lib/i18n.ts           Russian dictionary; Kazakh-ready structure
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

Run the preview with `npm run dev -- --port 3101` (or `npm run start -- --port 3101` after build). Use `NEXT_PUBLIC_API_URL=http://localhost:8001` and `NEXT_PUBLIC_USE_MOCKS=false`; rebuild after changing public environment variables.

- Experiment creation accepts the exact `ExperimentCreate` JSON contract, including reviewed prompt templates and output schemas. The server derives seeds; 60-bit JSON integers are preserved as strings where JavaScript would round them.
- Freeze asks for normalization/scoring hashes and an optional frozen final/synthetic dataset UUID. The manifest is read-only and contains model parameters, artifact hashes and seeds.
- There is no run-list endpoint. Runs created here are remembered in this browser; CLI runs can be opened by ID. The progress response omits config/dataset IDs, so attached runs do not imply a verified completed pilot for the selected experiment.
- Final stays disabled when local prerequisites are unmet. For a pilot in the derivation chain or created via CLI, the explicit API-check action opens a confirmation: a successful check **creates** the final plan. Server refusal details are shown verbatim. Start is a separate confirmed action.
- The matrix scans every cursor page without raw output. The inspector independently paginates with `include_raw=true`; condition/outcome filters apply to loaded pages because the API does not expose these filters.
- Call prompt hash, latency, tokens and per-call cost are DB fields omitted by `CallOut`. They are labelled unavailable, rather than inferred. Raw output is rendered as escaped React text in a monospace drawer.
- No analysis/export endpoints are mounted. The results section displays “Анализ ещё не выполнен” and never derives accuracy from `outcome=ok`.

Validation and live limitations are recorded in [RESEARCH-SMOKE.md](./RESEARCH-SMOKE.md).


## AI Assistant

Preview: `NEXT_PUBLIC_API_URL=http://localhost:8001 NEXT_PUBLIC_USE_MOCKS=false npm run dev -- --port 3101`.
For production, build with those same public variables, then `npm run start -- --port 3101`.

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

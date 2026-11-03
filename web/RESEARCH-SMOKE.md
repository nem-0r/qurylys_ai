> Historical research verification. The research-only proxy described below has since been removed; all API calls now use direct `NEXT_PUBLIC_API_URL` plus CORS. See [CHAT-SMOKE.md](./CHAT-SMOKE.md).

# Research Lab validation — 2026-11-04

All implementation and documentation changes for this task are in `web/`. No commit was created. Existing concurrent backend and other workspace changes were left untouched.

## Gates

- `npm run lint`: passed.
- `npm run typecheck`: passed.
- `npm run test`: **166 passed**, 9 files. Added tests cover outcome grouping (invalid_json + schema_error = model_failure), all config/run statuses, polling states, full six-condition/repetition matrices, terminal failures, call deduplication, opaque cursors, endpoint methods/payloads, exact 60-bit seeds, escaped raw strings, refusal details, same-origin transport and mock controls.
- `npm run build`: passed, including Next.js TypeScript and static generation.
- Production preview: `npm run start -- --port 3101`; `/research` returned HTTP 200. The preview was left running.

## Real backend smoke

Used only `http://localhost:8001`. The UI uses a same-origin research rewrite on port 3101 because the current backend does not send an allow-origin header for `http://localhost:3101`.

Imported the provided synthetic fixture through the available CLI, with uv cache directed into `web/.smoke/` and without syncing backend dependencies:

```sh
cd backend
UV_CACHE_DIR=/Users/a1/qurylys_ai/web/.smoke/uv-cache PYTHONDONTWRITEBYTECODE=1 \
  uv run --no-sync qurylys-research import-dataset tests/fixtures/research/synthetic_pilot_v1
```

Dataset: `01a1a2c7-84a4-77a6-9166-b89a9e486bfa` (`pilot`, 2 contract + 3 BoQ excerpts).

Experiment: `01a1a2c8-aa79-7732-885b-ecf155ab600d`, named `Frontend API smoke 2026-11-04`, provider `mock`, model `mock-smoke`, official backend v1 templates and output schemas, three repetitions. Created by POST to the API. No hosted provider or paid calls were used.

Verified:

| Operation | Observed result |
| --- | --- |
| POST experiment | 201, genuine draft response with derived seeds |
| GET experiment/list | 200, correct cursor envelope and experiment metadata |
| POST freeze | 200; genuine normalization/scoring hashes obtained from backend functions, params/model/seeds/artifact hashes in manifest |
| POST final without bound dataset | 409, real `config is not bound to a dataset; pass dataset_id` refusal |
| GET call pages with `include_raw=true` | 200; opaque cursor advances strictly by order_position |
| Full call plan via preview proxy | 90 unique calls over six pages (`limit=17`), 18 condition/repetition cells, five documents in every cell |
| Pause | 200, paused status |
| Resume | 202, in_progress status; started orphan returned to pending |
| Start on a paused run | 202; enqueue acceptance returns the existing paused status, so the UI continues polling |
| Cancel | 200, cancelled status; rows retained |
| Start on a cancelled run | 409, invalid-run-transition |

CLI-created smoke runs:

- `01a1a2c9-5fd7-7411-85c8-20f200075fe0`: 90 planned calls; CLI execution attempted a local mock call but failed writing the ledger (see below). Pause/resume/cancel verified; left cancelled.
- `01a1a2cb-71aa-7470-8d62-17bc85f61516`: created with `--max-calls 0`; zero calls executed. Pause/start/cancel verified; left cancelled.

The API/CLI smoke logs and input payloads are in ignored `web/.smoke/research-*` files. The frozen config and synthetic dataset remain available for inspection. These are plumbing checks, not research measurements.

## Backend/runtime blockers observed

The running API process returns HTTP 500 for:

- POST experiment runs: `TypeError: 'ChunkedIteratorResult' object is not subscriptable`, in `experiments._insert_plan` while constructing `texts = dict(...)`.
- GET run progress: the same exception in `experiments.run_progress` while constructing `by_status = dict(...)`.

Read-only server log inspection confirmed both tracebacks. Current source on disk contains `.all()` in these spots, which suggests the running process has older code loaded; the backend process was not restarted or modified as part of this frontend-only task.

The CLI's mock execution failed separately with `sqlalchemy.exc.NoReferencedTableError`: `llm_call_ledger.project_id` could not find table `project` in SQLAlchemy metadata. This prevented a successful terminal model output and completed-pilot smoke. No accuracy or CI was generated or displayed.

The UI surfaces HTTP failures and keeps the call inspector/matrix independently usable when progress cannot load. Successful live progress polling and completed-pilot/final execution remain unverified until the backend runtime is healthy.

## API gaps handled explicitly

Final inspection of the running `/openapi.json` and `api/v1/research.py` found no analysis/export or run-list routes.

- Config statuses: draft/frozen/superseded. Run kinds: pilot/final. Run statuses include paused and incomplete.
- Created live runs are remembered locally; existing CLI runs can be opened by ID. An attached ID does not prove membership in the selected config, since the progress response omits config_id/dataset_id.
- Final eligibility known locally disables the final button with an explanation. For a completed pilot outside the local list, the explicit API-check confirmation may create the final plan if the server accepts it; it never starts inference implicitly.
- Matrix aggregation fetches every cursor page without raw output. Inspector filtering is explicitly scoped to loaded pages, since the API does not support condition/outcome filters.
- CallOut omits rendered_prompt_sha256, latency, input/output tokens and per-call cost. Drawer fields say that the API does not return them. Raw output uses escaped React text, with outcome-derived parse/schema status. Aggregate cost comes only from run progress's ledger value.
- ExperimentOut omits draft params/templates; the frozen manifest exposes actual parameters and model configuration. Seeds that exceed JS integer precision stay exact strings.
- Results show exactly **“Анализ ещё не выполнен”**. No accuracy is inferred from successful parsing or completion.

Browser interaction/visual smoke was unavailable: the computer-use browser inventory was empty. HTTP, proxy, production build and transport/unit checks do not substitute for visual or interactive browser verification.

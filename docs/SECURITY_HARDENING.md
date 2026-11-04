# Security hardening (Codex review, 23 findings)

Scope: single-tenant MVP. Everything below is configured through `QURYLYS_*` env vars
(`backend/src/qurylys/core/config.py`).

## Authentication (finding #1)
- `QURYLYS_API_TOKEN` unset: API is open (trusted local dev). With `QURYLYS_ENV` != `dev` the API
  logs a `SECURITY` warning at startup.
- Set: every `/api/*` request needs `Authorization: Bearer <token>` (constant-time compare, 401
  problem+json otherwise). `/health*` and CORS preflight stay open.
- **Not implemented (out of scope):** per-project ACL / multi-user. One token = access to every
  project. Do not expose the service to untrusted users until a project-membership table and a
  per-request `project_id` check exist (see `.orchestrator/SECURITY_DB_FOLLOWUP.md`).
- The web client must send the token (not done here).

## Hosted LLM (findings #2-#6)
- Endpoint policy (`inference/endpoint.py`): loopback host => local, never hosted, never gets the
  key. Any other host => hosted: https only, no URL credentials, host must be in
  `QURYLYS_HOSTED_LLM_ALLOWED_HOSTS` (JSON list; default OpenAI, OpenRouter, Google). `extra.is_hosted`
  is ignored. A remote Ollama URL also counts as hosted (needs a price + budget).
- `extra.extra_body` is validated at construction: reserved keys (`model`, `max_tokens`, `messages`,
  `n`, ...) are always refused; hosted calls accept only `top_k, min_p, repetition_penalty,
  frequency_penalty, presence_penalty, stop, reasoning_effort`.
- Budget reservations live in one process-wide registry (`inference/budget.py`), so per-request
  guards (chat) and the research runner share them. Spend comes from the DB ledger.
- A hosted call that may have been billed (read timeout, 5xx, unreadable 200, opaque SDK error)
  is ledgered at the pessimistic estimate; connect failures, 4xx and 429 are free.
- Provider response bodies are no longer copied into errors/ledger for hosted endpoints.
- **Closed (migration 0005):** cross-process reservations in `llm_budget_reservation`, taken under
  `pg_advisory_xact_lock`; spend = ledger + open unexpired reservations. Verified by a 3-process
  race test (120 × 0.10 vs 2.00 cap → exactly 20 winners).

## Resource limits (findings #7, #8, #9)
- PDF parsing runs in a supervised child (`jobs/isolation.py`): `RLIMIT_AS`, `RLIMIT_CPU`, wall
  timeout, process-group kill, cancel poll; result returned as JSON (no pickle). Same for the
  upload-time page-count check. `QURYLYS_PIPELINE_ISOLATION=false` falls back to in-process.
  Limits: `PIPELINE_MEMORY_LIMIT_MB` (3072), `PIPELINE_CPU_LIMIT_S` (600),
  `PIPELINE_WALL_TIMEOUT_S` (900), `UPLOAD_INSPECT_*`.
- macOS: the kernel does not enforce `RLIMIT_AS`; CPU and wall limits still apply. Linux enforces all.
- Corrected decimal values: <= 64 chars, <= 28 digits, |exponent| bounded before any expansion.
- Body caps: uploads `MAX_UPLOAD_BYTES`, every other `/api` write `MAX_JSON_BODY_BYTES` (1 MiB).
  Quotas: `MAX_DOCUMENTS_PER_PROJECT`, `MAX_PROJECT_STORAGE_BYTES`, `MAX_ACTIVE_JOBS`.
  Concurrency (429): `MAX_CONCURRENT_UPLOADS`, `MAX_CONCURRENT_CHATS`. 0 disables a cap.
- **Open:** no per-client rate limiting (put a reverse proxy in front); no research-API quotas.

## Jobs (findings #12, #13, #15, #16, #20)
- Sweeper is scheduled by Celery beat every `SWEEPER_INTERVAL_S` (60 s):

      uv run celery -A qurylys.jobs.celery_app beat --loglevel=info
      uv run celery -A qurylys.jobs.celery_app worker -B --loglevel=info   # solo dev

  The sweeper locks job rows first (`FOR UPDATE SKIP LOCKED`), re-reads the current attempt and its
  lease under the lock, and uses a savepoint per job.
- Only the `uq_extraction_run_job_attempt_id` violation counts as duplicate delivery.
- Cancellation is polled between pipeline stages/pages (in-process) or by the child supervisor
  (isolated), and the job row is re-read after the lock before the final write.
- `document.page_count` is never reduced to the processed subset.

## Misc
- Unhandled exceptions return a generic 500 problem+json; logs carry request id, route, exception
  type and frames only (#11). Job `error_message` no longer includes exception text.
- Idempotent uploads claim the key first; concurrent same-key requests wait (<= 10 s) then replay,
  or get 409 `idempotency-in-progress` (#14).
- Job/review histories are capped and cursor-paged (#17); `GET /documents/{id}/jobs` returns
  `X-Next-Cursor`; `GET /documents/{id}/fields/{field_id}/reviews` pages the full history.
- Chat turns have a hard deadline (worker thread + timeout) (#18).
- Storage: originals `0400`, files `0600`, directories `0700` (#21).
- `/health/ready` returns 503 when Postgres or Redis is down (#22).
- `Settings` repr masks URL passwords and secrets (#23).

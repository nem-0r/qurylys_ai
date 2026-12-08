# Operations runbook

Companion to `docs/DEPLOY.md`. All commands assume the repo root on the server and

```sh
alias dc='docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod'
```

## 1. Daily checks

```sh
make prod-ps                          # everything running/healthy?
dc exec api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read().decode())"
dc logs --since 24h worker-control worker-pipeline worker-index worker-research | grep -E '"level": "(error|critical)"' | tail
df -h / && docker system df           # disk
ls -1 backups | tail -3               # last backup exists and is today's
```

## 2. Runbooks

### Worker crash / worker or beat not running

Symptoms: documents stay `QUEUED`/`PROCESSING`; `/health/ready` reports `workers: missing...` or `beat: missing`;
nothing in `dc logs worker-pipeline`.

Services: `worker-control` (queue `control`: sweepers, reconcilers, purge, heartbeat), `worker-pipeline` (queue
`pipeline`: OCR/extraction), `worker-index` (queue `index`), `worker-research` (queue `research`), `beat`.
Research batches cannot occupy the index consumer; sweepers run independently on `control`.
`/health/ready` names the missing part (`missing_queues:research` = research consumer absent);
`/metrics` shows `qurylys_queue_depth{queue=...}`.

1. `dc ps` - restart what is absent: `dc up -d worker-control worker-pipeline worker-index worker-research beat`.
2. **Beat must be running.** Without it nothing recovers lost jobs. `dc logs --tail 20 beat` should show
   `Scheduler: Sending due task sweep-stuck-jobs` every ~60 s.
3. Jobs lost with the worker are republished/reclaimed by `qurylys.sweep_stuck_jobs` within
   ~`sweeper_interval_s` (60 s) plus the stuck-job grace; check the task result line:
   `dc logs worker-control | grep sweeper.run` (`republished`, `reclaimed`, `failed` counts).
4. Worker killed by the OOM killer (`dmesg | grep -i oom`, `dc inspect worker-pipeline --format '{{.State.OOMKilled}}'`):
   a 3 GB PDF child cap exists; lower `QURYLYS_PIPELINE_MEMORY_LIMIT_MB` or raise the `worker-pipeline` `mem_limit`.
5. Redis lost its queue (data loss): jobs are still in Postgres; the sweeper republishes `QUEUED` jobs.

### Restore the database (and originals)

Drill (safe, never touches live data) - do monthly:

```sh
make backup
make restore BACKUP=backups/<latest>      # creates database qurylys_restore + restored_storage/ (uid 10001) + qdrant *_restore
dc exec postgres psql -U qurylys -d qurylys_restore -c 'select count(*) from document'
# clean up: dc exec postgres psql -U qurylys -d postgres -c 'DROP DATABASE qurylys_restore'
#           curl -X DELETE localhost:6333/collections/<name>_restore
```

Real recovery on a fresh/broken server:

1. Follow `DEPLOY.md` sections 1-3 on the new server (do not start api/workers/beat yet: `dc up -d postgres redis qdrant`).
2. Copy the backup directory to the server and verify: `cd backups/<ts> && shasum -a 256 -c MANIFEST.sha256`.
3. `dc stop api worker-control worker-pipeline worker-index worker-research beat web`; then restore straight into the
   service volume (extraction runs as root in a container, so files end up owned by uid/gid 10001
   with the archived modes 0400/0600/0700; the script chowns and verifies, and fails otherwise):
   `CONFIRM=yes TARGET_DB=qurylys QDRANT_SUFFIX= TARGET_STORAGE=volume:qurylys-prod_storage infra/scripts/restore.sh backups/<ts>`.
   Never extract `storage.tar.gz` with a plain host `tar` as an ordinary user: the service user could not
   read its 0400 originals.
4. (Step 4 is now part of step 3.) Check: `dc run --rm --no-deps api sh -c 'ls -ln /data/storage | head'` shows `10001 10001`.
5. `make prod-up`; verify `/health/ready`; open a document; run an assistant query.
6. If Qdrant snapshots were missing or stale, see "Qdrant re-index". Objectives: RPO 24 h, RTO 4 h.

What the backup contains: Postgres (documents, extractions, reviews, findings, research ledger,
LangGraph checkpoints), originals (`storage` volume), Qdrant snapshots, optional `EXTRA_PATHS`
(research exports: the prod stack mounts the `research_exports` volume at `/var/research_exports`, the CLI's
default output dir; `backup.sh` archives it as `volume_qurylys-prod_research_exports.tar.gz`. On dev they
live in `var/research_exports`: pass that in `EXTRA_PATHS`). Redis is intentionally excluded (transient queue).

### Qdrant re-index (lost or stale index)

The index is derived data; Postgres + originals are the source of truth.

1. Document indexes: set `QURYLYS_INDEX_PROJECT_INDEX_VERSION` to a new value (e.g. `pd2`), `dc up -d api worker-control worker-pipeline worker-index worker-research beat`.
   The beat task `sweep-unindexed-documents` (every 5 min, batch `sweep_batch=50`) re-enqueues every
   document whose indexed version differs. Watch progress: `dc logs -f worker-index | grep index.`
2. Norms corpus: `dc run --rm norms   # fetch + rebuild (DEPLOY.md "Build the Qdrant index")`.
3. The sweeper also randomly samples current-version `indexed` documents older than the grace period
   (`QURYLYS_INDEX_VERIFY_BATCH=20`, `QURYLYS_INDEX_SWEEP_GRACE_S=120` by default). It compares exact point
   counts filtered by document, project, index version and extraction run with the recorded chunk count;
   mismatches and a missing collection reset the sampled document to `pending` for re-indexing. A Qdrant
   outage leaves DB state unchanged. Sampling does not guarantee detection within one sweep, and a
   same-count corruption within the same generation is not detected. A zero-chunk document correctly
   remains indexed with zero points. Bump the version as in step 1 for an explicit full rebuild.
4. Restore from snapshot instead (faster): `infra/scripts/restore.sh` with `QDRANT_SUFFIX=` and `CONFIRM=yes`.

### Ollama down / slow

Symptoms: extraction `llm` stage failures, assistant timeouts. Rule-based extraction and retrieval keep working.

1. `dc ps ollama`; `dc logs --tail 50 ollama`; `dc exec ollama ollama list` (model present?).
2. Container restarted and model gone: `dc exec ollama ollama pull qwen3:4b-instruct-2507-q4_K_M`.
3. OOM: `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1` are already set; do not run research batches
   and document processing concurrently on 16 GB.
4. Truncated/garbled answers: confirm `OLLAMA_CONTEXT_LENGTH=8192` (`dc exec ollama env | grep CONTEXT`) and the
   **instruct** model tag.
5. To disable the LLM stage temporarily, start jobs with methods `["rule"]` only.

### Disk full

1. `df -h`, `docker system df -v | head -40`, `du -xh /var/lib/docker/volumes | sort -h | tail`.
2. Safe, immediate: `docker image prune -af` (old images), `docker builder prune -af`, delete old `backups/*`,
   `journalctl --vacuum-size=200M`. Container logs are already capped at 5 x 20 MB per service.
3. Postgres on a full disk refuses writes and may fail to start: free space **before** restarting it.
4. Growth sources and bounded fixes: see "Retention" below.
5. Redis `noeviction` will refuse writes when full (`maxmemory 256mb`); that is intentional - queue depth
   `dc exec redis redis-cli llen celery` should be near 0.

### Rotate the API token

1. `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` -> new value.
2. Edit `QURYLYS_API_TOKEN` in `infra/.env.prod`.
3. `dc up -d api caddy web` (edge mode A: Caddy injects the token; BFF mode: web reads `API_TOKEN`). Worker/beat
   do not use it. Expect a few seconds of 401 for in-flight requests.
4. Old token is invalid immediately. Rotate the basic-auth hash the same way (`caddy hash-password`, edit
   `BASIC_AUTH_HASH`, `dc up -d caddy`). Never put the token in `NEXT_PUBLIC_*` variables or git.

### Migrations (finding #25)

Migrations 0005/0006 contain plain `CREATE INDEX`, CHECK validation and in-transaction backfills; on a large
database they hold locks that block the API.

* The `migrate` service sets `PGOPTIONS="-c lock_timeout=10s -c statement_timeout=30min"`: a migration that
  cannot get its lock fails fast instead of queueing every request behind it. Re-run in a quiet moment.
* Procedure for any release with new revisions: announce a maintenance window, `make backup`,
  `dc stop api worker-control worker-pipeline worker-index worker-research beat` (queued work waits safely), `make prod-migrate`, `make prod-up`.
* Review new migrations for: `CREATE INDEX CONCURRENTLY` (needs `autocommit_block()`), `NOT VALID` +
  later `VALIDATE CONSTRAINT`, batched backfills (10k rows per transaction), no table rewrite
  (`ALTER COLUMN TYPE`, adding a column with a volatile default).
* CI proves every revision applies, downgrades to base and re-applies on an empty database; it does **not**
  prove duration on real data. Rehearse large migrations on a restored copy (`make restore`, point
  `QURYLYS_DATABASE_URL` at `qurylys_restore`) and time it.
* Rollback: `dc run --rm migrate alembic downgrade -1`, or restore the pre-release backup.

### Retention and storage growth (finding #21)

What grows and what bounds it today:

| Data | Bound today | Action |
|---|---|---|
| idempotency records | purged hourly by beat | none |
| originals | per-project cap `QURYLYS_MAX_PROJECT_STORAGE_BYTES` (5 GB) and `MAX_DOCUMENTS_PER_PROJECT` | shared storage admission thresholds below; immutable history retained |
| extraction runs / BoQ / evidence / findings copies (reprocess adds new rows) | **none** | manual: see below; automated retention is a follow-up |
| LangGraph checkpoints, budget reservations, research JSONL/exports | **none** | follow-up |
| container logs | json-file 5 x 20 MB | none |
| backups | `RETENTION_DAYS` (14) | tune; off-site copy keeps its own policy |

Storage admission uses `QURYLYS_STORAGE_MIN_FREE_BYTES` (default 256 MiB) and
`QURYLYS_STORAGE_MAX_BYTES` (default 50 GiB; zero disables the aggregate limit).
Before consuming an upload/derived stream, reserve its `max_bytes` in the check;
staging writes are serialized across processes with a filesystem lock. All regular
files under storage count, including staging and retained uncertain originals.
Workers recheck capacity before PDF/OCR/model pipeline execution and use bounded
transient retries on refusal. Readiness returns storage `capacity-exhausted`/503
when a maximum upload cannot fit. Metrics expose `qurylys_storage_free_bytes`,
`used_bytes`, `min_free_bytes`, `max_bytes`, and `admission_available` (same prefix),
with cached refresh and storage source-error reporting.

This is admission control, not a filesystem quota or a bound on future OCR/DB/temp
output. External writers can consume disk after a check; Postgres, model caches,
research exports outside storage, and container volumes need separate disk monitoring.
Capacity usage (`used_bytes`) is a cached counter: the tree is walked (metadata only) at
most once per `QURYLYS_STORAGE_USAGE_TTL_S` (default 45 s), never under the global staging
lock; uploads add/subtract their own bytes immediately, other processes' writes and manual
deletions become visible at the next refresh (bounded drift = TTL). `/health/ready` probes
only `tmp/` (never `originals/`/`derived/`, never `mkdir`: a missing mount reports
`unavailable`) and caches the result ~10 s. The pilot assumes a modest local filesystem and
responsive kernel.

Abandoned staging cleanup is an explicit operator command, **dry-run by default**:
`cd backend && python -m qurylys.documents.storage_maintenance` (use the backend environment).
`--apply` removes only eligible `tmp/upload-XXXXXXXX.part` regular files after the
24-hour grace (`--grace-seconds`). A successful DB query is required first, but it is a
fail-closed gate only (document keys are originals-relative and never name staging files);
in-flight uploads are protected by the flock lease and the grace. Database errors abort. Exact names, no-follow directory/file descriptors, inode
checks and nonblocking file locks protect symlinks, hard links and active files.
The writer retains its lease through inspection/promotion even past the grace;
process exit releases it. Legacy temp names are deliberately left untouched.
No automatic schedule is installed. Test cleanup runs only against temporary fixtures.

Originals (including uncertain-COMMIT orphans), raw outputs, derived history,
append-only audit rows and checkpoints are **never removed by this command**.
A negative DB SELECT does not prove an original safe to delete: an ambiguous
transaction may still commit. Their retention/reconciliation policy remains
unresolved and requires explicit agreement; staging cleanup does not close that policy.

Monitor: `dc exec postgres psql -U qurylys -c "select relname, pg_size_pretty(pg_total_relation_size(oid)) from pg_class where relkind='r' and relnamespace='public'::regnamespace order by pg_total_relation_size(oid) desc limit 15"`
and `docker system df`. Alert at 70 % disk. Reclaim bloat after large deletes with `VACUUM (ANALYZE)`.
Do not delete derived rows by hand without a backup; the application keeps history for audit.

## 3. Observability

### Structured logs

`qurylys.core.logging.configure_logging()` is called at API import and by the Celery hooks (`setup_logging`,
`beat_init`, `worker_process_init`; `worker_hijack_root_logger=False`). structlog **and** stdlib (uvicorn, celery) records
are one JSON object per line with `timestamp, level, logger, event` plus any bound `request_id`, `job_id`,
`document_id`, `project_id`, `run_id`, `celery_task_id`, `celery_task`. Secret-looking keys are redacted. Env:
`QURYLYS_LOG_JSON=1` (set in the prod compose), `QURYLYS_LOG_LEVEL`.

The id chain: the outermost API middleware accepts or creates `X-Request-ID`, binds it, writes one `http.request` line
(method, route template, status, duration_ms; `/health*` and `/metrics` only when 5xx), and the Celery
`before_task_publish` hook copies it into the message headers; the worker rebinds it in `task_prerun`. Task bodies bind
`job_id/document_id/project_id` (`process_document`) or `document_id/run_id` (`index_document`).

Query examples: `dc logs --since 1h worker-pipeline | jq -c 'select(.job_id=="<uuid>")'`; follow one request across
services with `dc logs --since 1h api worker-pipeline worker-index worker-research | jq -c 'select(.request_id=="<id>")'`.

Key events: `http.request`, `task.finished` (task, state, runtime_s, small result), `task.failed`, `job.finished`
(outcome), `job.unexpected_error`, `job.persist_failed`, `sweeper.run` (republished, reclaimed, failed),
`sweeper.index_run` (enqueued), `sweeper.purge_idempotency`, `index.finished`, `index.failed`, `worker.ready` (queues).
The research reconciler's result list is in its `task.finished` line.

### Log-based alerts (minimal, no extra infrastructure)

Run from cron every 5 minutes (or feed `dc logs` to Loki/Vector later) and notify by mail/Telegram. Prefer the metric
alerts below once Prometheus scrapes `/metrics`.

| Alert | Pattern (JSON logs) | Threshold |
|---|---|---|
| job failures | `event` in `job.unexpected_error`, `job.persist_failed`, `isolation.child_failed` | >= 3 in 15 min, or failed/total > 10 % |
| sweeper reclaiming work | `event == "sweeper.run"` with `reclaimed > 0` or `republished > 0` | > 0 on 3 consecutive runs = a worker is dying/stuck |
| beat/sweeper silent | **absence** of `sweeper.run` lines (or `/health/ready` `beat != ok`) | none in 5 min |
| index problems | `index.failed`, `index.enqueue_failed`, `index.sweep_enqueue_failed` | any |
| budget refusals | `BudgetExceededError` / `budget` in api+worker error lines | any (cap reached; owner decision) |
| dependency down | `/health/ready` != 200 (external probe, e.g. UptimeRobot on the domain) | 2 consecutive failures |
| disk | `df` > 80 %, backup dir has no file < 26 h old | |

Readiness checks PostgreSQL through a fresh, unpooled asynchronous connection with a
2-second client deadline covering connection and `SELECT 1`. This also detects a paused
server, for which server-side `statement_timeout` cannot run. It does not consume a
potentially stuck application-pool connection. Local OS DNS/kernel responsiveness and
storage metadata traversal remain outside a universal wall-clock guarantee. A direct
handler smoke with Docker Desktop manually paused returned503 in4.13s, including Redis
and Qdrant checks (`var/readiness-db-paused-live.log`); the existing API process must be
restarted to use new source.

### Metrics (`GET /metrics`, Prometheus text)

Internal only: Caddy does not route it; scrape `api:8000/metrics` from a Prometheus on the compose network
(`QURYLYS_METRICS_ENABLED=0` disables it). Database-derived families are grouped queries over small or append-only
tables, cached for `QURYLYS_METRICS_CACHE_TTL_S` (15 s); `qurylys_metrics_source_errors{source}` is 1 when a source failed.

| Family | Source | Meaning |
|---|---|---|
| `qurylys_http_requests_total{method,route,status}`, `qurylys_http_request_duration_seconds` | API process | by route template (no ids in labels); per API process, resets on restart |
| `qurylys_jobs{status}` | PostgreSQL | current processing jobs by status |
| `qurylys_oldest_queued_job_age_seconds` | PostgreSQL | **the key backlog alert** (0 when nothing is `QUEUED`) |
| `qurylys_documents_by_index_status{status}` | PostgreSQL | not_indexed / pending / indexed / failed |
| `qurylys_llm_calls_total{purpose,outcome,hosted}`, `qurylys_llm_tokens_total{purpose,direction}`, `qurylys_llm_cost_usd_total{purpose,hosted}`, `qurylys_llm_budget_refusals_total` | `llm_call_ledger` | every provider attempt, any purpose |
| `qurylys_queue_depth{queue}` | Redis `LLEN` | control / pipeline / index / research, plus legacy `celery` (should be 0) |
| `qurylys_workers_alive`, `qurylys_worker_heartbeat_age_seconds{host}`, `qurylys_beat_heartbeat_age_seconds` | Redis heartbeats | NaN beat age = never seen |
| `qurylys_job_runs_total{outcome}`, `qurylys_job_stage_seconds{stage}` (histogram) | workers via Redis | per-run outcome and stage duration |
| `qurylys_sweeper_jobs_total{action}`, `qurylys_sweeper_index_enqueued_total`, `qurylys_sweeper_last_run_timestamp{sweeper}` | workers via Redis | reclaim / republish / fail counts, last run |
| `qurylys_celery_task_seconds{task,state}` (histogram), `qurylys_index_runs_total{status}` | workers via Redis | runtime per task |

Suggested alerts (Prometheus + Grafana as a compose `monitoring` profile is still a follow-up): `qurylys_oldest_queued_job_age_seconds > 600`,
`time() - qurylys_sweeper_last_run_timestamp{sweeper="jobs"} > 300`, `qurylys_workers_alive == 0`,
`qurylys_beat_heartbeat_age_seconds > 180`, `sum(rate(qurylys_http_requests_total{status=~"5.."}[5m])) / sum(rate(qurylys_http_requests_total[5m])) > 0.02`,
`qurylys_queue_depth{queue="control"} > 20`.

### Worker / beat liveness

Each worker process writes `qurylys:heartbeat:worker:<host>` (TTL 60 s, lists its queues) from a daemon thread, so a worker
busy with a 20 min OCR task still counts as alive. Beat is proven end to end by the `qurylys.heartbeat` task it schedules on
`control` every 30 s (`qurylys:heartbeat:beat`, TTL 150 s). `/health/ready` returns `workers` and `beat`; absent = status
`degraded` with HTTP 200, or HTTP 503 when `QURYLYS_HEALTH_REQUIRE_WORKERS=1` (set in the prod compose, so the uptime probe
sees a dead worker). Each worker container checks its role-specific Redis heartbeat, and beat checks
its own heartbeat; `celery inspect ping` is avoided because it flaps while a solo worker runs a long task.

For local Redis diagnosis, run `cd backend && uv run python scripts/diagnose_liveness.py`.
It reads the beat-key TTL and depths of the four default Redis priority lists for `control`,
sampling at most the oldest five messages per list. Only heartbeat expiry offsets are printed;
message bodies, arbitrary headers, task IDs and broker credentials are excluded. Worker registration
counts distinguish dedicated control consumers from consumers also subscribed to other queues.
This adds at most four SCAN calls and 32 GETs, deduplicates keys, tolerates expired/malformed
registrations, and marks truncated scans; counts are observations, not process-isolation proof.
It does not publish/consume tasks, refresh heartbeat keys, load models or restart services. Reads are not an
atomic snapshot; custom Redis key prefixes/priority steps and other transports are unsupported.
A missing beat key plus sampled expired heartbeats proves delayed control consumption, but does
not by itself distinguish a shared busy solo worker, host suspension or scheduler trouble.
Correlate with worker task start/finish times. A combined local `make worker` can delay control
behind OCR/index/research work; a dedicated queue name alone does not isolate execution.
At a coordinated idle handoff, replace the combined worker with `make worker-control` and
`make worker-heavy` in separate terminals (exactly one embedded beat, in control). Do not start
a duplicate beat or interrupt a live processing task just to clear a readiness warning. Verify
that heartbeat expiry clears under subsequent real workload; deployment isolation remains the
separate production workers defined above.

### Storage and retrieval capability readiness

`/health/ready` also reports `storage` and `qdrant`. Storage probes create a tiny uniquely named file
in each of `tmp`, `originals` and `derived`, then write, fsync, read and remove it. Existing blobs are
never opened or removed. A storage failure yields HTTP 503. Work is fixed, but local filesystem calls
assume a responsive kernel/filesystem; a Python deadline cannot interrupt a hung filesystem syscall.

Qdrant is optional: configured index/chat URLs receive `GET /readyz` (at most two distinct URLs,
one-second transport timeouts, no retries). Failure yields `qdrant: unavailable`, `status: degraded`
and HTTP 200 when required dependencies/workers are healthy, including with
`QURYLYS_HEALTH_REQUIRE_WORKERS=1`. It is `disabled` only when indexing is disabled and chat is
unconfigured. Probes never load a model. OS DNS resolution is outside the transport timeout, and a
healthy Qdrant process does not prove collection completeness or retrieval quality.

## 4. Follow-ups (not implemented)

1. **Retention jobs**: archive/delete superseded extraction runs, old checkpoints, reservations, research traces
   beyond N days; orphan/temp file cleanup; global disk-budget admission (finding #21).
2. **`output: "standalone"`** in `web/next.config.ts` (the Dockerfile injects it at build time if missing).
3. ~~Next.js BFF~~ done: it is the only production routing (DEPLOY.md section 5). Open: per-user login instead of basic auth.
4. `web` `npm run e2e` is implemented (Playwright + axe; see `web/README.md`) and invoked by CI. Local
   browser evidence does not establish a successful remote CI run or production-topology smoke.
5. Qdrant loss detection uses the sampled, generation-filtered count check described above; a full
   audit command and same-count content-integrity checks are still open.
6. Bundled Prometheus + Grafana (`monitoring` profile) and OpenTelemetry traces.
7. Upgrading from the single-queue release: leftover messages in the legacy `celery` queue are consumed by
   `worker-pipeline` (it listens on `pipeline,celery`); once `qurylys_queue_depth{queue="celery"}` stays 0, drop `,celery`.

## 5. Known gaps in CI (finding #26)

CI covers lint/types/unit/integration, migration up/down/up + model match, web lint/test/build, production
image builds with a backend import/OCR-language smoke, and compose validation. Still **not** covered: a live
full-stack smoke (upload -> process -> index -> assistant) against real Qdrant/Tesseract data, reboot and
crash-recovery drills (manual, `DEPLOY.md` section 7), the restore drill (manual monthly), real E5/Ollama
inference, `pip-audit` (npm audit is advisory), image vulnerability scanning, and migration duration on
production-sized data.

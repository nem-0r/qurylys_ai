# Operations runbook

Companion to `docs/DEPLOY.md`. All commands assume the repo root on the server and

```sh
alias dc='docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod'
```

## 1. Daily checks

```sh
make prod-ps                          # everything running/healthy?
curl -fsS localhost:8000/health/ready # (inside: dc exec api ...) database, redis, embedder
dc logs --since 24h worker | grep -E '"level": "(error|critical)"' | tail
df -h / && docker system df           # disk
ls -1 backups | tail -3               # last backup exists and is today's
```

## 2. Runbooks

### Worker crash / worker or beat not running

Symptoms: documents stay `QUEUED`/`PROCESSING`; nothing in `dc logs worker`.

1. `dc ps worker beat` - restart if absent: `dc up -d worker beat`.
2. **Beat must be running.** Without it nothing recovers lost jobs. `dc logs --tail 20 beat` should show
   `Scheduler: Sending due task sweep-stuck-jobs` every ~60 s.
3. Jobs lost with the worker are republished/reclaimed by `qurylys.sweep_stuck_jobs` within
   ~`sweeper_interval_s` (60 s) plus the stuck-job grace; check the task result line:
   `dc logs worker | grep sweep_stuck_jobs` (`republished`, `reclaimed`, `failed` counts).
4. Worker killed by the OOM killer (`dmesg | grep -i oom`, `dc inspect worker --format '{{.State.OOMKilled}}'`):
   a 3 GB PDF child cap exists; lower `QURYLYS_PIPELINE_MEMORY_LIMIT_MB` or raise the worker `mem_limit`.
5. Redis lost its queue (data loss): jobs are still in Postgres; the sweeper republishes `QUEUED` jobs.

### Restore the database (and originals)

Drill (safe, never touches live data) - do monthly:

```sh
make backup
make restore BACKUP=backups/<latest>      # creates database qurylys_restore + restored_storage/ + qdrant *_restore
dc exec postgres psql -U qurylys -d qurylys_restore -c 'select count(*) from document'
# clean up: dc exec postgres psql -U qurylys -d postgres -c 'DROP DATABASE qurylys_restore'
#           curl -X DELETE localhost:6333/collections/<name>_restore
```

Real recovery on a fresh/broken server:

1. Follow `DEPLOY.md` sections 1-3 on the new server (do not start api/worker/beat yet: `dc up -d postgres redis qdrant`).
2. Copy the backup directory to the server and verify: `cd backups/<ts> && shasum -a 256 -c MANIFEST.sha256`.
3. `dc stop api worker beat web`; then
   `CONFIRM=yes TARGET_DB=qurylys QDRANT_SUFFIX= TARGET_STORAGE=/tmp/restored infra/scripts/restore.sh backups/<ts>`.
4. Put the originals into the volume:
   `docker run --rm -v qurylys-prod_storage:/dst -v /tmp/restored:/src alpine sh -c 'cp -a /src/. /dst/'`.
5. `make prod-up`; verify `/health/ready`; open a document; run an assistant query.
6. If Qdrant snapshots were missing or stale, see "Qdrant re-index". Objectives: RPO 24 h, RTO 4 h.

What the backup contains: Postgres (documents, extractions, reviews, findings, research ledger,
LangGraph checkpoints), originals (`storage` volume), Qdrant snapshots, optional `EXTRA_PATHS`
(research exports live in `var/research_exports` on dev; mount a volume and pass it in `EXTRA_PATHS`
if you keep exports on the server). Redis is intentionally excluded (transient queue).

### Qdrant re-index (lost or stale index)

The index is derived data; Postgres + originals are the source of truth.

1. Document indexes: set `QURYLYS_INDEX_PROJECT_INDEX_VERSION` to a new value (e.g. `pd2`), `dc up -d api worker beat`.
   The beat task `sweep-unindexed-documents` (every 5 min, batch `sweep_batch=50`) re-enqueues every
   document whose indexed version differs. Watch progress: `dc logs -f worker | grep index.`
2. Norms corpus: `dc run --rm worker sh -c "python scripts/build_index.py --recreate"`.
3. Known gap (Codex finding #13): if the Qdrant volume is wiped but the DB still says `indexed` at the
   current version, the sweeper does not notice. Bump the version as in step 1 (this forces a rebuild).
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
  `dc stop api worker beat` (queued work waits safely), `make prod-migrate`, `make prod-up`.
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
| originals | per-project cap `QURYLYS_MAX_PROJECT_STORAGE_BYTES` (5 GB) and `MAX_DOCUMENTS_PER_PROJECT` | no global cap: watch `df`; lower caps per project |
| extraction runs / BoQ / evidence / findings copies (reprocess adds new rows) | **none** | manual: see below; automated retention is a follow-up |
| LangGraph checkpoints, budget reservations, research JSONL/exports | **none** | follow-up |
| container logs | json-file 5 x 20 MB | none |
| backups | `RETENTION_DAYS` (14) | tune; off-site copy keeps its own policy |

Monitor: `dc exec postgres psql -U qurylys -c "select relname, pg_size_pretty(pg_total_relation_size(oid)) from pg_class where relkind='r' and relnamespace='public'::regnamespace order by pg_total_relation_size(oid) desc limit 15"`
and `docker system df`. Alert at 70 % disk. Reclaim bloat after large deletes with `VACUUM (ANALYZE)`.
Do not delete derived rows by hand without a backup; the application keeps history for audit.

## 3. Observability

### Structured logs

`qurylys.core.logging.configure_logging()` renders structlog **and** stdlib (uvicorn, celery) records as one
JSON object per line with `timestamp, level, logger, event` plus any bound `request_id`, `job_id`,
`document_id`, `project_id`, `run_id`, `celery_task_id`. Secret-looking keys are redacted. Env:
`QURYLYS_LOG_JSON=1` (set in the prod compose), `QURYLYS_LOG_LEVEL`. It is **not yet called** by the app
(see follow-ups) - until then API/worker logs are plain uvicorn/celery text and the log alerts below use
the text patterns shown in parentheses.

Query examples: `dc logs --since 1h worker | jq -c 'select(.job_id=="<uuid>")'`; follow one request with
`jq 'select(.request_id=="<id>")'` across `api` and `worker` once the id is propagated into the task payload.

### Log-based alerts (minimal, no extra infrastructure)

Run from cron every 5 minutes (or feed `dc logs` to Loki/Vector later) and notify by mail/Telegram:

| Alert | Pattern (current text logs) | Threshold |
|---|---|---|
| job failures | `job.unexpected_error`, `job.persist_failed`, `isolation.child_failed` | >= 3 in 15 min, or failed/total > 10 % |
| sweeper reclaiming work | celery result line of `qurylys.sweep_stuck_jobs` with `'reclaimed': N` / `'republished': N` | N > 0 on 3 consecutive runs = worker is dying/stuck |
| beat/sweeper silent | **absence** of `sweep_stuck_jobs` result line | none in 5 min |
| index problems | `index.failed`, `index.enqueue_failed`, `index.sweep_enqueue_failed` | any |
| budget refusals | `BudgetExceededError` / `budget` in api+worker error lines | any (cap reached; owner decision) |
| dependency down | `/health/ready` != 200 (external probe, e.g. UptimeRobot on the domain) | 2 consecutive failures |
| disk | `df` > 80 %, backup dir has no file < 26 h old | |

### Metrics plan (follow-up app change)

Add a `/metrics` Prometheus endpoint (internal network only, not routed by Caddy) with:
`qurylys_jobs_total{status}`, `qurylys_job_duration_seconds{stage}`, `qurylys_queue_depth` (Redis `LLEN`),
`qurylys_oldest_queued_job_age_seconds` (the single most useful alert), `qurylys_sweeper_last_run_timestamp`,
`qurylys_sweeper_reclaimed_total`, `qurylys_index_pending_documents`, `qurylys_llm_budget_remaining_usd`,
`qurylys_llm_refusals_total`, `qurylys_http_request_duration_seconds`. Add Prometheus + Grafana (or Grafana
Cloud agent) as compose services under a `monitoring` profile; alert on queue age > 10 min, no sweeper run in
5 min, 5xx rate > 2 %.

## 4. Follow-ups (app changes owned by other agents)

1. **Call `configure_logging()`** at startup: in `api/main.py` (top-level, before app creation) and in
   `jobs/celery_app.py` call `from qurylys.core.logging import install_celery_hooks; install_celery_hooks()`
   and set `worker_hijack_root_logger=False`. Add `beat_init`/`worker_process_init` -> `configure_logging()`.
2. **Request id**: HTTP middleware that reads/creates `X-Request-ID`, calls `bind_context(request_id=...)`,
   returns the header, and passes `request_id` in task kwargs so workers rebind it (request -> job -> model).
3. **Bind job context** in `jobs/tasks.py` (`bind_context(job_id=..., document_id=..., project_id=...)`).
4. **Sweeper log line**: `sweep_stuck_jobs` should `log.info("sweeper.run", republished=, reclaimed=, failed=)`.
5. **Worker/beat heartbeat**: sweeper writes `qurylys:heartbeat:beat` (TTL 3 min) to Redis; `/health/ready`
   reports worker/beat/queue-age so the load balancer/uptime probe sees a dead worker (finding #22). Then add a
   compose healthcheck for `beat`.
6. **Prometheus `/metrics`** as above.
7. **Retention jobs**: archive/delete superseded extraction runs, old checkpoints, reservations, research traces
   beyond N days; orphan/temp file cleanup; global disk-budget admission (finding #21).
8. **`output: "standalone"`** in `web/next.config.ts` (the Dockerfile injects it at build time if missing).
9. **Next.js BFF** that proxies `/api/v1/*` server-side with `API_INTERNAL_URL`/`API_TOKEN` (routing mode B).
10. `web` `e2e` npm script (CI runs it automatically once defined).
11. Missing Qdrant detection when the volume is lost but DB says indexed (finding #13).

## 5. Known gaps in CI (finding #26)

CI covers lint/types/unit/integration, migration up/down/up + model match, web lint/test/build, production
image builds with a backend import/OCR-language smoke, and compose validation. Still **not** covered: a live
full-stack smoke (upload -> process -> index -> assistant) against real Qdrant/Tesseract data, reboot and
crash-recovery drills (manual, `DEPLOY.md` section 7), the restore drill (manual monthly), real E5/Ollama
inference, `pip-audit` (npm audit is advisory), image vulnerability scanning, and migration duration on
production-sized data.

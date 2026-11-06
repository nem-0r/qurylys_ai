# Deploying Qurylys AI on one Ubuntu server

Target: a single Ubuntu 22.04/24.04 server, 16 GB RAM, 4+ vCPU, 100+ GB SSD, no GPU. Everything
runs in Docker Compose (`infra/docker-compose.prod.yml`): Postgres, Redis, Qdrant, API, Celery
workers, Celery beat, web and Caddy (automatic TLS). Optional local Ollama needs a larger host
(24 GiB minimum by configured ceilings); it is outside the 16 GiB base budget. Day-2 procedures:
`docs/OPERATIONS.md`.

## 0. What you get

```
internet -> Caddy :443 (TLS, basic auth) -+-> web  (Next.js standalone)
                                          +-> api  (FastAPI)  -> postgres / redis / qdrant / ollama
                          worker-control / worker-pipeline / worker-index / worker-research (independent Celery solo consumers) + beat (sweepers)  -> same services, shared `storage` volume
```

Only 80/443 are published (Qdrant is bound to 127.0.0.1 for backups). Postgres and Redis are not
reachable from outside the Docker network.

## 1. Prepare the server

```sh
sudo apt-get update && sudo apt-get -y upgrade
sudo apt-get -y install ca-certificates curl git ufw python3
curl -fsSL https://get.docker.com | sudo sh            # Docker Engine + compose plugin
sudo usermod -aG docker "$USER" && newgrp docker
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw allow 443/udp
sudo ufw enable
```

Docker starts on boot; every service has `restart: unless-stopped`, so the stack returns after a
reboot without a separate systemd unit. Point a DNS A record for your domain at the server **before**
the first start (Caddy requests the certificate on first contact).

## 2. Get the code and configure

```sh
git clone <repo-url> qurylys_ai && cd qurylys_ai
cp infra/.env.prod.example infra/.env.prod && chmod 600 infra/.env.prod
```

Edit `infra/.env.prod`:

| Variable | How to set |
|---|---|
| `DOMAIN`, `ACME_EMAIL` | public host name and a monitored e-mail |
| `POSTGRES_PASSWORD` | `python3 -c "import secrets;print(secrets.token_urlsafe(24))"` |
| `QURYLYS_API_TOKEN` | `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` - the API refuses requests without it |
| `BASIC_AUTH_USER` / `BASIC_AUTH_HASH` | `docker run --rm caddy:2-alpine caddy hash-password --plaintext 'PASSWORD'`; paste the hash **single-quoted** |
| `QURYLYS_HOSTED_LLM_*` | leave disabled unless the owner authorised sending documents to a hosted model |

`infra/.env.prod` is gitignored (`.env.*`). Never commit it.

## 3. First start

```sh
make prod-up               # builds both images, runs `alembic upgrade head`, starts everything
make prod-ps               # all services should be running / healthy
# the API is internal-only (not routable from the internet); check readiness from the server:
docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod exec api \
  python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read().decode())"
curl -fsS -o /dev/null -w '%{http_code}\n' -u staff:PASSWORD https://$DOMAIN/    # UI through Caddy + basic auth
```

The first build downloads CPU torch and compiles the web bundle (10-20 min on 4 vCPU). The embedding
model (`intfloat/multilingual-e5-small`, 470 MB) downloads into the `hfcache` volume on first use.
OCR data (rus, kaz, eng) is baked into the backend image.

### Build the Qdrant index (norms)

```sh
docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod run --rm norms
```

`norms` is a one-shot service (profile `tools`, never started by `up`). It downloads the norm PDFs
(needs outbound internet), writes them to the persistent `norms` volume (`/var/norms`, owned by uid
10001 in the image), then embeds them into Qdrant at `http://qdrant:6333` (the scripts default to
`localhost:6333`, wrong inside a container, so the URL is passed explicitly). The embedding model is
cached in the `hfcache` volume. Re-run it any time; `build_index.py --recreate` rebuilds the corpus.
Do **not** run the scripts through `worker-pipeline` with `sh -c`: that fails on the image layout.

(Project documents are indexed automatically by the worker; norms are the shared corpus.)

### Optional: local LLM (Ollama)

Use a host with at least 24 GiB RAM for this profile. The default 16 GiB deployment uses rules/mock
providers or an explicitly configured and authorised model endpoint outside this host. This does
not authorise hosted calls or sending private documents to external services.

```sh
make prod-up PROFILES="--profile llm"
docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod exec ollama \
  ollama pull qwen3:4b-instruct-2507-q4_K_M
```

* Use the **instruct** tag. The default `qwen3:4b` is a thinking model and spends the output budget
  on `<think>` tokens.
* `OLLAMA_CONTEXT_LENGTH=8192` is set in the compose file. The Ollama default (4096) silently
  truncates our prompts (extraction allows ~30 000 characters of RU/KZ text).
* CPU inference is slow; measure latency on your documents (`docs/PERFORMANCE.md`) before promising
  turnaround times. The model needs ~3 GB RAM, the container is capped at 6 GB.

## 4. Sizing and limits (16 GB)

| Service | `mem_limit` | Notes |
|---|---|---|
| postgres | 1.5 GB | `shared_buffers=512MB` |
| redis | 320 MB | `maxmemory 256mb`, `noeviction`, AOF `everysec` |
| qdrant | 1.5 GB | |
| api | 2 GB | one uvicorn process (one E5 copy) |
| worker-pipeline | 4 GB | OCR + PDF child (3 GB cap); queue `pipeline` (+ legacy `celery`) |
| worker-index | 1.5 GB | E5 embedding; queue `index` only |
| worker-research | 512 MB | HTTP model calls; queue `research` only; no in-process model |
| worker-control | 256 MB | sweepers, reconcilers, purge, heartbeat; queue `control` only |
| beat | 320 MB | |
| web / caddy | 640 / 192 MB | |
| ollama (profile) | 6 GB | |

Default steady services total **12.69 GiB** of limits, leaving about 3.3 GiB on a 16 GiB host for the
OS and page cache. With local Ollama they total **18.69 GiB**, so provision at least 24 GiB. The
one-shot migration adds 512 MiB; norms rebuilding adds 3 GiB and should run in a maintenance window
with heavy workers stopped. These are configured ceilings, not measured resident memory or a
throughput guarantee. The full production topology is not sized for an 8 GiB host; the combined
development worker remains available for local demos.

Research and index consumers run independently, so a provider call occupying the research solo
worker does not block queued indexing. CPU, database, Qdrant and external provider contention can
still increase latency; measure the deployed workload before promising an indexing SLO. The
model-free queue-isolation regression is `cd backend && uv run pytest tests/unit/test_prod_worker_fairness.py`.
Do not raise `--workers` on the API or add worker containers without budgeting another ~1-4 GB each
(finding #16: every embedding process loads its own E5 copy).

## 5. Routing (BFF only)

There is exactly one production topology; it is not switchable:

```
internet -> Caddy (TLS, basic auth) -> web:3000 (Next.js, BFF at /api/v1/*) -> api:8000 (internal)
```

* The `api`, workers, Postgres, Redis, Ollama live on the `internal` Docker network. Caddy is only on
  the `edge` network (shared with `web`), so it cannot reach the API and nothing routes `/api` to it.
* Every browser request to `/api/v1/*` is handled by the BFF (`web/src/app/api/[...path]/route.ts`),
  which rejects cross-origin/cross-site requests (Origin vs the `Host` header, `Sec-Fetch-Site`) and
  only then calls the API with the server-only token. A routing mode that sends `/api` straight to
  FastAPI would bypass those CSRF checks; do not add one.
* The web container is configured by `QURYLYS_API_URL=http://api:8000` and `QURYLYS_API_TOKEN`
  (from `.env.prod`); both are read at runtime and never reach the browser bundle. Caddy does not
  receive the token. Build web with an **empty** `NEXT_PUBLIC_API_URL` (same origin).
* Basic auth is a shared credential, a stop-gap until per-user login. Caddy forwards `Host`
  unchanged and sets `X-Forwarded-Proto`; the BFF's origin check depends on both.
* `/docs`, `/openapi.json`, `/metrics` and `/health*` are not published. Use
  `docker compose ... exec api ...` (section 3) or scrape on the internal network.

## 6. Upgrades

```sh
git pull
make backup                  # always, before migrations
make prod-up                 # rebuilds changed images, runs migrate, restarts changed services
make prod-ps
```

Tag releases with `QURYLYS_VERSION=<git sha>` in `.env.prod` to keep the previous image for rollback
(`docker image ls qurylys-backend`). Rolling back code that has newer migrations applied needs
`alembic downgrade` or a restore (`docs/OPERATIONS.md` "Migrations").

## 7. Verify reboot and crash recovery (do this once before go-live)

```sh
sudo reboot                                              # after reboot: make prod-ps  -> all up
docker kill $(docker compose -f infra/docker-compose.prod.yml ps -q worker-pipeline)   # during a running job
# job returns to QUEUED/PROCESSING -> beat sweeper republishes/reclaims it within ~2 minutes
docker compose -f infra/docker-compose.prod.yml stop redis    # /health/ready -> 503
docker compose -f infra/docker-compose.prod.yml start redis   # recovers; QUEUED jobs are republished by the sweeper
```

## 8. Backups (schedule it)

```sh
sudo tee /etc/cron.d/qurylys-backup <<'EOF'
17 2 * * * ubuntu cd /home/ubuntu/qurylys_ai && OFFSITE_CMD='rclone copy "$1" remote:qurylys-backups/' RETENTION_DAYS=14 infra/scripts/backup.sh >> /var/log/qurylys-backup.log 2>&1
EOF
```

Backups on the same disk do not survive disk loss: set `OFFSITE_CMD` (rclone/rsync/S3) and test the
restore drill monthly (`docs/OPERATIONS.md`). Suggested objectives: RPO 24 h (nightly), RTO 4 h.

## 9. GPU variant

Build with `TORCH_VARIANT=gpu` (keeps the CUDA wheels from `uv.lock`; image grows by several GB),
install the NVIDIA driver + `nvidia-container-toolkit`, and add to the `worker`/`api`/`ollama`
services:

```yaml
    deploy:
      resources:
        reservations:
          devices: [{ driver: nvidia, count: all, capabilities: [gpu] }]
```

The CPU image is the tested default (CI builds it). The GPU variant is untested.

## 10. Known limits

* Single server: no HA. Postgres/Redis/Qdrant failure means downtime until restart or restore.
* Basic auth is shared; the app has a single-tenant bearer token (no per-user accounts).
* CPU torch is installed from the PyTorch index pinned to the version in `uv.lock` but without wheel
  hashes (the lock itself resolves the CUDA build). Mirror the wheel if you need strict provenance.

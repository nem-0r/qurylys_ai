#!/usr/bin/env bash
# Consistent-enough backup of everything the platform cannot regenerate:
#   1. PostgreSQL            pg_dump -Fc (custom format; includes LangGraph checkpoint tables)
#   2. Original documents    tar.gz of the storage directory / docker volume
#   3. Qdrant                snapshot API, one snapshot per collection (DERIVED data: it can be rebuilt
#                            from Postgres+originals by the beat sweeper, the snapshot only saves time)
#   4. EXTRA_PATHS           e.g. research exports / JSONL traces outside storage
# Redis is NOT backed up: it holds only the transient Celery queue; the sweeper re-publishes lost jobs.
#
# Order matters: Postgres is dumped first, storage second. A document uploaded in between exists in
# storage but not in the dump (harmless orphan); the reverse (row without file) cannot happen.
#
# Usage:  infra/scripts/backup.sh                       # prod stack (infra/.env.prod)
#         COMPOSE_FILE=infra/docker-compose.yml PG_USER=qurylys PG_DB=qurylys \
#           STORAGE_SRC=var/storage infra/scripts/backup.sh     # local dev stack
# Env:    BACKUP_DIR (default ./backups)  RETENTION_DAYS (default 14)  QDRANT_URL
#         STORAGE_SRC  path, or volume:<name> (default volume:qurylys-prod_storage)
#         EXTRA_PATHS  space separated paths added to the archive
#         EXTRA_VOLUMES docker volumes archived too (default: qurylys-prod_research_exports if it exists)
#         OFFSITE_CMD  command run with the backup dir as $1, e.g. 'rclone copy "$1" b2:qurylys/'
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/infra/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-$ROOT/infra/.env.prod}"
[ -f "$ENV_FILE" ] && { set -a; . "$ENV_FILE"; set +a; }
PG_USER="${PG_USER:-${POSTGRES_USER:-qurylys}}"
PG_DB="${PG_DB:-${POSTGRES_DB:-qurylys}}"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
STORAGE_SRC="${STORAGE_SRC:-volume:qurylys-prod_storage}"
EXTRA_PATHS="${EXTRA_PATHS:-}"

ENV_ARGS=(); [ -f "$ENV_FILE" ] && ENV_ARGS=(--env-file "$ENV_FILE")
dc() { docker compose -f "$COMPOSE_FILE" "${ENV_ARGS[@]+"${ENV_ARGS[@]}"}" "$@"; }
log() { printf '%s backup: %s\n' "$(date -u +%FT%TZ)" "$*"; }

TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/$TS"
mkdir -p "$OUT"
trap 'rc=$?; [ $rc -ne 0 ] && { log "FAILED (exit $rc); partial dir kept at $OUT.failed"; mv "$OUT" "$OUT.failed" 2>/dev/null || true; }' EXIT

log "1/4 postgres $PG_DB"
dc exec -T postgres pg_dump -U "$PG_USER" -d "$PG_DB" -Fc --no-owner > "$OUT/postgres.dump"
[ -s "$OUT/postgres.dump" ] || { log "empty dump"; exit 1; }

log "2/4 originals ($STORAGE_SRC)"
case "$STORAGE_SRC" in
  volume:*)
    docker run --rm -v "${STORAGE_SRC#volume:}":/src:ro -v "$OUT":/out alpine \
      tar -C /src -czpf /out/storage.tar.gz . ;;
  *)
    src="$STORAGE_SRC"; [ "${src#/}" = "$src" ] && src="$ROOT/$src"
    mkdir -p "$src"; tar -C "$src" --numeric-owner -czpf "$OUT/storage.tar.gz" . ;;
esac

log "3/4 qdrant snapshots ($QDRANT_URL)"
mkdir -p "$OUT/qdrant"
if curl -fsS --max-time 5 "$QDRANT_URL/collections" -o "$OUT/qdrant/collections.json" 2>/dev/null; then
  for c in $(python3 -c 'import json,sys;print(" ".join(c["name"] for c in json.load(open(sys.argv[1]))["result"]["collections"]))' "$OUT/qdrant/collections.json"); do
    name="$(curl -fsS -X POST "$QDRANT_URL/collections/$c/snapshots?wait=true" \
      | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"]["name"])')"
    curl -fsS "$QDRANT_URL/collections/$c/snapshots/$name" -o "$OUT/qdrant/$c.snapshot"
    curl -fsS -X DELETE "$QDRANT_URL/collections/$c/snapshots/$name?wait=true" >/dev/null  # keep server disk small
    log "   collection $c -> qdrant/$c.snapshot"
  done
else
  log "   qdrant unreachable: skipped (index is rebuilt by the sweeper after restore)"
fi

log "4/4 extra paths: ${EXTRA_PATHS:-none}"
if [ -n "$EXTRA_PATHS" ]; then
  # shellcheck disable=SC2086
  tar -czf "$OUT/extra.tar.gz" $EXTRA_PATHS
fi

# Docker volumes with non-regenerable files, e.g. EXTRA_VOLUMES="qurylys-prod_research_exports"
for v in ${EXTRA_VOLUMES-qurylys-prod_research_exports}; do
  if docker volume inspect "$v" >/dev/null 2>&1; then
    log "   volume $v -> volume_$v.tar.gz"
    docker run --rm -v "$v":/src:ro -v "$OUT":/out alpine tar -C /src -czpf "/out/volume_$v.tar.gz" .
  fi
done

( cd "$OUT" && find . -type f ! -name MANIFEST.sha256 -print0 | sort -z | xargs -0 shasum -a 256 > MANIFEST.sha256 )
printf 'created_utc=%s\npg_db=%s\nstorage_src=%s\nalembic_head=%s\n' "$TS" "$PG_DB" "$STORAGE_SRC" \
  "$(dc exec -T postgres psql -U "$PG_USER" -d "$PG_DB" -Atc 'select version_num from alembic_version' 2>/dev/null || echo unknown)" > "$OUT/INFO.txt"

log "retention: deleting backups older than $RETENTION_DAYS days"
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '2*Z' -mtime +"$RETENTION_DAYS" -exec rm -rf {} +

if [ -n "${OFFSITE_CMD:-}" ]; then
  log "offsite: $OFFSITE_CMD"
  bash -c "$OFFSITE_CMD" _ "$OUT"
else
  log "WARNING: OFFSITE_CMD not set - this copy lives on the same disk as the data"
fi
trap - EXIT
log "OK $OUT ($(du -sh "$OUT" | cut -f1))"

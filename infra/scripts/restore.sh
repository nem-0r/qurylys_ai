#!/usr/bin/env bash
# Restore a backup made by backup.sh. By default restores into a SCRATCH database and directory so
# it can never overwrite live data (this is the restore drill). Restoring over the live system needs
# an explicit TARGET_DB=<live name> and CONFIRM=yes, and the api/worker/beat must be stopped first.
#
# Usage: infra/scripts/restore.sh backups/20260101T020000Z
# Env:   TARGET_DB (default <db>_restore)   TARGET_STORAGE (default <backup>/restored_storage; a path, or
#        volume:<name> e.g. volume:qurylys-prod_storage to restore straight into the service volume)
#        STORAGE_UID / STORAGE_GID (default 10001: the backend image's `qurylys` user; the API/worker
#        must be able to read originals - modes 0400/0600/0700 are preserved from the archive)
#        QDRANT_SUFFIX (default _restore; collections are restored as <name><suffix>; set to ""
#        and CONFIRM=yes to replace live collections)   SKIP_QDRANT=1
#        COMPOSE_FILE / ENV_FILE / PG_USER / PG_DB / QDRANT_URL as in backup.sh
set -euo pipefail

BK="${1:?usage: restore.sh <backup-dir>}"
BK="$(cd "$BK" && pwd)"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/infra/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-$ROOT/infra/.env.prod}"
[ -f "$ENV_FILE" ] && { set -a; . "$ENV_FILE"; set +a; }
PG_USER="${PG_USER:-${POSTGRES_USER:-qurylys}}"
PG_DB="${PG_DB:-${POSTGRES_DB:-qurylys}}"
TARGET_DB="${TARGET_DB:-${PG_DB}_restore}"
TARGET_STORAGE="${TARGET_STORAGE:-$BK/restored_storage}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
QDRANT_SUFFIX="${QDRANT_SUFFIX-_restore}"

ENV_ARGS=(); [ -f "$ENV_FILE" ] && ENV_ARGS=(--env-file "$ENV_FILE")
dc() { docker compose -f "$COMPOSE_FILE" "${ENV_ARGS[@]+"${ENV_ARGS[@]}"}" "$@"; }
log() { printf '%s restore: %s\n' "$(date -u +%FT%TZ)" "$*"; }

if [ "$TARGET_DB" = "$PG_DB" ] || [ -z "$QDRANT_SUFFIX" ]; then
  [ "${CONFIRM:-}" = "yes" ] || { echo "Refusing to overwrite live data without CONFIRM=yes (stop api/worker/beat first)"; exit 2; }
fi

log "verifying checksums"
( cd "$BK" && shasum -a 256 -c MANIFEST.sha256 --quiet ) || { log "CHECKSUM MISMATCH"; exit 1; }

log "postgres -> database $TARGET_DB"
dc exec -T postgres psql -U "$PG_USER" -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$TARGET_DB\" WITH (FORCE)" -c "CREATE DATABASE \"$TARGET_DB\""
dc exec -T postgres pg_restore -U "$PG_USER" -d "$TARGET_DB" --no-owner --exit-on-error < "$BK/postgres.dump"

STORAGE_UID="${STORAGE_UID:-10001}"; STORAGE_GID="${STORAGE_GID:-10001}"
log "originals -> $TARGET_STORAGE (owner $STORAGE_UID:$STORAGE_GID, modes preserved)"
# Extract as root INSIDE a container: a host tar run by an ordinary user would give every file to that
# user, and the uid-10001 service could then not read its 0400 originals. -p keeps modes.
case "$TARGET_STORAGE" in
  volume:*) MOUNT="${TARGET_STORAGE#volume:}" ;;
  *) mkdir -p "$TARGET_STORAGE"; MOUNT="$(cd "$TARGET_STORAGE" && pwd)" ;;
esac
docker run --rm -v "$MOUNT":/dst -v "$BK":/bk:ro alpine sh -ec "
  tar -C /dst -xzpf /bk/storage.tar.gz
  chown -R $STORAGE_UID:$STORAGE_GID /dst
  chmod 700 /dst
  bad=\$(find /dst \\( ! -user $STORAGE_UID -o ! -group $STORAGE_GID \\) | wc -l)
  [ \"\$bad\" = 0 ] || { echo \"ownership fix failed for \$bad paths\"; exit 1; }
  echo \"originals: \$(find /dst -type f | wc -l) files, modes: \$(find /dst -type f -exec stat -c %a {} + | sort | uniq -c | tr '\\n' ' ')\"
"

if [ -z "${SKIP_QDRANT:-}" ] && ls "$BK"/qdrant/*.snapshot >/dev/null 2>&1; then
  for snap in "$BK"/qdrant/*.snapshot; do
    c="$(basename "$snap" .snapshot)"; target="$c$QDRANT_SUFFIX"
    log "qdrant $c -> collection $target"
    curl -fsS -X POST "$QDRANT_URL/collections/$target/snapshots/upload?priority=snapshot&wait=true" \
      -H 'Content-Type: multipart/form-data' -F "snapshot=@$snap" >/dev/null
  done
else
  log "qdrant: no snapshots restored (rebuild: see docs/OPERATIONS.md 'Qdrant re-index')"
fi

log "verify: row counts in $TARGET_DB"
dc exec -T postgres psql -U "$PG_USER" -d "$TARGET_DB" -Atc \
  "select 'alembic_version', version_num from alembic_version union all
   select 'public tables', count(*)::text from information_schema.tables where table_schema='public'"
log "OK. Scratch objects: database $TARGET_DB, dir $TARGET_STORAGE, qdrant collections *$QDRANT_SUFFIX"

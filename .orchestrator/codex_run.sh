#!/usr/bin/env bash
# Run a Codex task and auto-resume the same session after usage/rate limits reset.
# Usage: codex_run.sh <task-file> <log-file> [sandbox=workspace-write]
# Env: CODEX_RETRY_WAIT (sec, default 900), CODEX_MAX_HOURS (default 12)
set -u
TASK_FILE="$1"; LOG="$2"; SANDBOX="${3:-workspace-write}"
WAIT="${CODEX_RETRY_WAIT:-900}"; MAX_HOURS="${CODEX_MAX_HOURS:-12}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIMIT_RE='usage limit|rate limit|rate_limit|429|quota|Too Many Requests|try again (at|in)'
deadline=$(( $(date +%s) + MAX_HOURS*3600 ))
# Quality settings: strongest configured model at high reasoning effort (override via env).
CODEX_MODEL="${CODEX_MODEL:-gpt-6.1-sol}"; CODEX_EFFORT="${CODEX_EFFORT:-high}"
NET=(-c sandbox_workspace_write.network_access=true -m "$CODEX_MODEL" -c model_reasoning_effort="$CODEX_EFFORT")

: > "$LOG"; echo "[$(date '+%F %T')] start $TASK_FILE" >> "$LOG"
codex exec -C "$REPO" -s "$SANDBOX" "${NET[@]}" --skip-git-repo-check - < "$TASK_FILE" >> "$LOG" 2>&1
rc=$?
while [ $rc -ne 0 ] && tail -n 40 "$LOG" | grep -Eqi "$LIMIT_RE"; do
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "[$(date '+%F %T')] GIVING UP after ${MAX_HOURS}h of limits" >> "$LOG"; exit 75
  fi
  echo "[$(date '+%F %T')] limit hit, sleeping ${WAIT}s then resuming same session" >> "$LOG"
  sleep "$WAIT"
  SID=$(grep -m1 -Eo 'session id: [0-9a-f-]+' "$LOG" | tail -1 | awk '{print $3}')
  [ -n "$SID" ] || { echo "no session id found, cannot resume" >> "$LOG"; exit 76; }
  (cd "$REPO" && codex exec resume "$SID" "${NET[@]}" --skip-git-repo-check \
    "Usage limits were reset. Continue the previous task exactly where you stopped; do not redo finished work. Finish with the same final report format." ) >> "$LOG" 2>&1
  rc=$?
done
echo "[$(date '+%F %T')] done rc=$rc" >> "$LOG"
exit $rc

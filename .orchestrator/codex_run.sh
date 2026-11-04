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
# Stall watchdog: kill the run if the log has not grown for CODEX_STALL_S seconds (default 1200).
STALL="${CODEX_STALL_S:-1200}"
run_with_watchdog() {
  # $1 = stdin file (async jobs get /dev/null as stdin otherwise), rest = command
  local in="$1"; shift
  "$@" < "$in" >> "$LOG" 2>&1 &
  local pid=$! last size idle=0
  last=$(wc -c < "$LOG")
  while kill -0 "$pid" 2>/dev/null; do
    sleep 30; size=$(wc -c < "$LOG")
    if [ "$size" -eq "$last" ]; then idle=$((idle+30)); else idle=0; last=$size; fi
    if [ "$idle" -ge "$STALL" ]; then
      echo "[$(date '+%F %T')] STALLED ${STALL}s without output — killing pid $pid" >> "$LOG"
      pkill -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null; sleep 5; kill -9 "$pid" 2>/dev/null
      wait "$pid" 2>/dev/null; return 124
    fi
  done
  wait "$pid"
}
run_with_watchdog "$TASK_FILE" codex exec -C "$REPO" -s "$SANDBOX" "${NET[@]}" --skip-git-repo-check -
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

#!/usr/bin/env bash
# Run Codex repeatedly on its standing goal until GOAL_DONE or STOP file appears.
# Waits for the orchestrator to commit Codex's previous web/ changes before starting the next
# iteration (max wait CODEX_COMMIT_WAIT, default 45 min) so reviews/commits stay sane.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"; O="$REPO/.orchestrator"
LOGDIR="${CODEX_GOAL_LOGDIR:-$O/codex_reports/logs}"; mkdir -p "$LOGDIR"
MAX_ITERS="${CODEX_MAX_ITERS:-40}"; WAIT_COMMIT="${CODEX_COMMIT_WAIT:-2700}"
for i in $(seq 1 "$MAX_ITERS"); do
  [ -f "$O/codex_reports/GOAL_DONE" ] && { echo "goal done"; exit 0; }
  [ -f "$O/CODEX_STOP" ] && { echo "stop requested"; exit 0; }
  # never run two Codex writers at once
  while pgrep -f "codex exec .*workspace-write" >/dev/null; do sleep 30; done
  waited=0
  while [ -n "$(git -C "$REPO" status --porcelain -- web)" ] && [ $waited -lt "$WAIT_COMMIT" ]; do
    sleep 60; waited=$((waited+60))
  done
  # re-check after the (possibly long) waits so a STOP/GOAL_DONE set meanwhile is honoured
  [ -f "$O/codex_reports/GOAL_DONE" ] && { echo "goal done"; exit 0; }
  [ -f "$O/CODEX_STOP" ] && { echo "stop requested"; exit 0; }
  echo "[$(date '+%F %T')] iteration $i" >> "$LOGDIR/loop.log"
  "$O/codex_run.sh" "$O/CODEX_GOAL.md" "$LOGDIR/iter_$i.log" workspace-write
  echo "[$(date '+%F %T')] iteration $i rc=$?" >> "$LOGDIR/loop.log"
done

#!/usr/bin/env bash
# One writer; no commit wait; full repository scope authorized by owner.
set -eu
RUNNER_DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="${CODEX_GOAL_LOGDIR:-$RUNNER_DIR/codex_reports/logs}"
mkdir -p "$LOGDIR"
exec python3 "$RUNNER_DIR/codex_supervisor.py" "$RUNNER_DIR/CODEX_GOAL.md" "$LOGDIR/supervisor.log" workspace-write --cycle

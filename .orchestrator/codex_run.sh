#!/usr/bin/env bash
# Same-thread resume after account limits; default wait 18000s, no time cutoff.
set -eu
RUNNER_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$RUNNER_DIR/codex_supervisor.py" "$@"

#!/usr/bin/env bash
# Start the separated deployment instance (see DEPLOY.md).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# Legacy in-place deployments used logs/run.pid. Do not start a second server.
if [[ -f "$ROOT/logs/run.pid" ]] && kill -0 "$(cat "$ROOT/logs/run.pid")" 2>/dev/null; then
  echo "Legacy in-place Tank Arena is already running: PID $(cat "$ROOT/logs/run.pid")"
  echo "Stop it with bash stop.sh, then see DEPLOY.md for migration."
  exit 0
fi
exec bash "$ROOT/deploy/tank.sh" start "$@"

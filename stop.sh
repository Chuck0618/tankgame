#!/usr/bin/env bash
# Stop both the separated instance and any legacy in-place deployment.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$ROOT/logs/run.pid" ]]; then
  PID="$(cat "$ROOT/logs/run.pid")"
  if kill -0 "$PID" 2>/dev/null; then kill "$PID" || true; fi
  rm -f "$ROOT/logs/run.pid"
  echo "Legacy in-place Tank Arena stopped"
fi
exec bash "$ROOT/deploy/tank.sh" stop "$@"

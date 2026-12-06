#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [[ ! -f "$ROOT/logs/run.pid" ]]; then echo "No PID file"; exit 0; fi
PID="$(cat "$ROOT/logs/run.pid")"
if kill -0 "$PID" 2>/dev/null; then kill "$PID"; fi
rm -f "$ROOT/logs/run.pid"
echo "Tank Arena stopped"

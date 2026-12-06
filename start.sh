#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/logs"
if [[ -f "$ROOT/logs/run.pid" ]] && kill -0 "$(cat "$ROOT/logs/run.pid")" 2>/dev/null; then
  echo "Tank Arena is already running: PID $(cat "$ROOT/logs/run.pid")"
  exit 0
fi
nohup bash "$ROOT/run.sh" >>"$ROOT/logs/run.log" 2>&1 &
echo $! >"$ROOT/logs/run.pid"
sleep 1
kill -0 "$(cat "$ROOT/logs/run.pid")"
echo "Tank Arena started: http://127.0.0.1:8000/"

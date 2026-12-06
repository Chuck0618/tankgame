#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
if [[ -z "${PYTHON:-}" && -x .venv/bin/python ]]; then PYTHON="$ROOT/.venv/bin/python"; fi
PYTHON="${PYTHON:-python3}"
mkdir -p logs
"$PYTHON" -m arena.server --host 127.0.0.1 --port 8000 >logs/server.log 2>&1 &
SERVER=$!
"$PYTHON" -m clients.launch >logs/clients.log 2>&1 &
CLIENTS=$!
cleanup() { kill "$CLIENTS" "$SERVER" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
printf 'Tank Arena: http://127.0.0.1:8000/\nServer PID %s; AI launcher PID %s\n' "$SERVER" "$CLIENTS"
wait "$SERVER"

#!/usr/bin/env bash
set -euo pipefail
python -m arena.server --host 0.0.0.0 --port 8000 --no-auto-start &
SERVER=$!
python -m clients.launch &
CLIENTS=$!
cleanup() { kill "$CLIENTS" "$SERVER" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
wait -n "$SERVER" "$CLIENTS"

#!/usr/bin/env bash
# Backward-compatible container entrypoint; runtime state is in /instance.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export TANK_INSTANCE="${TANK_INSTANCE:-/instance}"
export TANK_HOST="${TANK_HOST:-0.0.0.0}"
exec bash "$ROOT/deploy/tank.sh" run "$@"

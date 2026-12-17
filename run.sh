#!/usr/bin/env bash
# Development launcher. Runtime files live in ${TANK_INSTANCE:-$HOME/tankgame-instance}.
# Production deployment guide: DEPLOY.md
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec bash "$ROOT/deploy/tank.sh" run "$@"

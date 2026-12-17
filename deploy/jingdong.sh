#!/usr/bin/env bash
# Production profile for the jingdong host. Run on jingdong itself.
set -euo pipefail
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export TANK_INSTANCE="${TANK_INSTANCE:-/home/jingdong/apps/tank-instance}"
export TANK_HOST="${TANK_HOST:-127.0.0.1}"
export TANK_PORT="${TANK_PORT:-8000}"
export TANK_REPLAYS_DIR="${TANK_REPLAYS_DIR:-/mnt/nfs/tankgame/replays}"
exec bash "$DEPLOY_DIR/tank.sh" "$@"

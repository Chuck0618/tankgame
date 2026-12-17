#!/usr/bin/env bash
# One-command bootstrap for a fresh machine:
#   curl -fsSL https://raw.githubusercontent.com/Chuck0618/tankgame/main/deploy/bootstrap.sh | bash
# Environment: TANK_HOME (clone location), TANK_INSTANCE (runtime data),
#              TANK_PORT, TANK_HOST, TANK_REPO_URL, TANK_BRANCH.
set -euo pipefail

REPO_URL="${TANK_REPO_URL:-https://github.com/Chuck0618/tankgame.git}"
BRANCH="${TANK_BRANCH:-main}"
HOME_DIR="${TANK_HOME:-$HOME/tankgame}"

if ! command -v git >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update && sudo apt-get install -y git
  else
    echo "git is required. Install git and re-run." >&2
    exit 1
  fi
fi

if [[ -d "$HOME_DIR/.git" ]]; then
  echo "[bootstrap] Updating $HOME_DIR"
  git -C "$HOME_DIR" pull --ff-only
else
  echo "[bootstrap] Cloning $REPO_URL -> $HOME_DIR"
  git clone --branch "$BRANCH" --single-branch "$REPO_URL" "$HOME_DIR"
fi

exec bash "$HOME_DIR/deploy/tank.sh" deploy "$@"

#!/usr/bin/env bash
# Tank Arena deployment tool.
# Source tree and runtime instance are deliberately separated:
#   source   = arena/, clients/, presets/, public/, config/*.example.json
#   instance = config/*.json (writable), presets/, data/, logs/, replays/, .venv/
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DEFAULT="$(cd "$SCRIPT_DIR/.." && pwd)"
INSTANCE="${TANK_INSTANCE:-$HOME/tankgame-instance}"
COMMAND="${1:-deploy}"

# deployment.env is written by install; explicit environment variables win.
[[ -f "$INSTANCE/deployment.env" ]] && source "$INSTANCE/deployment.env"
SRC="${TANK_SRC:-${SRC:-$SRC_DEFAULT}}"
HOST="${TANK_HOST:-${HOST:-0.0.0.0}}"
PORT="${TANK_PORT:-${PORT:-8000}}"
AUTO_START="${TANK_AUTO_START:-${AUTO_START:-1}}"
# An explicitly empty TANK_REPLAYS_DIR means local instance storage. This matters
# when migrating an existing instance away from an NFS/external replay symlink.
if [[ ${TANK_REPLAYS_DIR+x} ]]; then
  REPLAYS_DIR="$TANK_REPLAYS_DIR"
else
  REPLAYS_DIR="${REPLAYS_DIR:-}"
fi
VENV_PY="$INSTANCE/.venv/bin/python"

log() { printf '\033[1;32m[tank]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[tank] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

check_deps() {
  local missing=() cmd
  for cmd in g++ make python3 curl; do command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd"); done
  python3 -c 'import ensurepip' >/dev/null 2>&1 || missing+=("python3-venv")
  if ((${#missing[@]})); then
    if [[ "${TANK_INSTALL_DEPS:-1}" == "1" ]] && command -v apt-get >/dev/null 2>&1; then
      log "Installing build dependencies with apt-get (may ask for sudo password)"
      sudo apt-get update
      sudo apt-get install -y build-essential zlib1g-dev python3 python3-venv python3-pip curl git
    else
      die "Missing commands: ${missing[*]}. Debian/Ubuntu: sudo apt-get install -y build-essential zlib1g-dev python3 python3-venv python3-pip curl git"
    fi
  fi
  for cmd in g++ make python3 curl; do command -v "$cmd" >/dev/null 2>&1 || die "Still missing: $cmd"; done
  python3 -c 'import ensurepip' >/dev/null 2>&1 || die "Python venv support missing (install python3-venv)"
}

install() {
  check_deps
  [[ -f "$SRC/arena/main.cpp" ]] || die "Source tree not found: $SRC"
  log "Source:   $SRC"
  log "Instance: $INSTANCE"
  mkdir -p "$INSTANCE"/{config,data,logs,presets}
  if [[ -n "$REPLAYS_DIR" ]]; then
    log "Replay storage: $REPLAYS_DIR"
    mkdir -p "$REPLAYS_DIR"
    if [[ -d "$INSTANCE/replays" && ! -L "$INSTANCE/replays" ]]; then
      [[ -z "$(ls -A "$INSTANCE/replays")" ]] || die "$INSTANCE/replays is non-empty; move its contents to $REPLAYS_DIR first"
      rmdir "$INSTANCE/replays"
    fi
    ln -sfn "$REPLAYS_DIR" "$INSTANCE/replays"
  else
    if [[ -L "$INSTANCE/replays" ]]; then
      # Remove only the symlink, never its target. Existing external/NFS replay
      # files are deliberately left untouched; new matches will be stored locally.
      log "Replay storage: local $INSTANCE/replays (replacing symlink)"
      rm "$INSTANCE/replays"
    fi
    mkdir -p "$INSTANCE/replays"
  fi

  log "Creating Python virtual environment"
  if [[ ! -x "$VENV_PY" || ! -x "$INSTANCE/.venv/bin/pip" ]]; then
    rm -rf "$INSTANCE/.venv"
    python3 -m venv "$INSTANCE/.venv"
  fi
  "$INSTANCE/.venv/bin/pip" install --disable-pip-version-check -q -r "$SRC/requirements.txt"

  log "Building C++ server"
  make -C "$SRC" all

  # Real config is writable instance state; examples are only defaults.
  local name
  for name in strategies roster match; do
    if [[ ! -f "$INSTANCE/config/$name.json" ]]; then
      cp "$SRC/config/$name.example.json" "$INSTANCE/config/$name.json"
      log "Created config/$name.json from example"
    fi
  done
  # Built-in presets are refreshed on install/update; custom presets made by the
  # panel live in this instance directory and are not tracked by git.
  cp "$SRC"/presets/*.py "$INSTANCE/presets/"
  [[ -e "$INSTANCE/public" ]] || ln -s "$SRC/public" "$INSTANCE/public"

  {
    printf 'SRC=%q\n' "$SRC"
    printf 'HOST=%q\n' "$HOST"
    printf 'PORT=%q\n' "$PORT"
    printf 'AUTO_START=%q\n' "$AUTO_START"
    printf 'REPLAYS_DIR=%q\n' "$REPLAYS_DIR"
  } >"$INSTANCE/deployment.env"
  log "Install complete"
}

pid_alive() { [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

start() {
  [[ -x "$SRC/build/tank-server" && -f "$INSTANCE/config/strategies.json" ]] || install
  if pid_alive "$INSTANCE/logs/server.pid"; then
    log "Already running: http://127.0.0.1:$PORT/ (PID $(cat "$INSTANCE/logs/server.pid"))"
    return 0
  fi
  # Clean up orphaned clients if a previous server died unexpectedly.
  if pid_alive "$INSTANCE/logs/clients.pid"; then
    kill "$(cat "$INSTANCE/logs/clients.pid")" 2>/dev/null || true
    rm -f "$INSTANCE/logs/clients.pid"
  fi
  local auto_arg="--auto-start"
  [[ "$AUTO_START" == "1" ]] || auto_arg="--no-auto-start"
  cd "$INSTANCE"
  log "Starting C++ server on $HOST:$PORT"
  nohup "$SRC/build/tank-server" --host "$HOST" --port "$PORT" "$auto_arg" >>logs/server.log 2>&1 &
  echo $! >logs/server.pid
  log "Starting AI clients"
  nohup env PYTHONPATH="$SRC${PYTHONPATH:+:$PYTHONPATH}" TANK_CONFIG_DIR="$INSTANCE/config" \
    "$VENV_PY" -m clients.launch --server "ws://127.0.0.1:$PORT/ws/ai" >>logs/clients.log 2>&1 &
  echo $! >logs/clients.pid

  local i health=""
  for i in $(seq 1 40); do
    health="$(curl -fsS --max-time 2 "http://127.0.0.1:$PORT/api/health" 2>/dev/null || true)"
    [[ -n "$health" ]] && break
    sleep 0.5
  done
  if [[ -z "$health" ]]; then
    tail -n 30 logs/server.log logs/clients.log >&2 || true
    stop || true
    die "Server failed health check; see $INSTANCE/logs/"
  fi
  log "READY  http://127.0.0.1:$PORT/"
  log "Health: $health"
  log "Logs:   $INSTANCE/logs/"
}

stop() {
  local pidfile pid
  for pidfile in "$INSTANCE/logs/clients.pid" "$INSTANCE/logs/server.pid"; do
    [[ -f "$pidfile" ]] || continue
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
    rm -f "$pidfile"
  done
  log "Stopped (if it was running)"
}

status() {
  if pid_alive "$INSTANCE/logs/server.pid"; then
    log "Running: http://127.0.0.1:$PORT/"
    curl -fsS --max-time 3 "http://127.0.0.1:$PORT/api/health" || true
    printf '\n'
  else
    log "Not running"
    return 1
  fi
}

run() {
  # Foreground mode for development and systemd/docker supervisors.
  [[ -x "$SRC/build/tank-server" && -f "$INSTANCE/config/strategies.json" ]] || install
  local auto_arg="--auto-start"
  [[ "$AUTO_START" == "1" ]] || auto_arg="--no-auto-start"
  cd "$INSTANCE"
  "$SRC/build/tank-server" --host "$HOST" --port "$PORT" "$auto_arg" >logs/server.log 2>&1 &
  local server=$!
  env PYTHONPATH="$SRC${PYTHONPATH:+:$PYTHONPATH}" TANK_CONFIG_DIR="$INSTANCE/config" \
    "$VENV_PY" -m clients.launch --server "ws://127.0.0.1:$PORT/ws/ai" >logs/clients.log 2>&1 &
  local clients=$!
  cleanup() { kill "$clients" "$server" 2>/dev/null || true; }
  trap cleanup EXIT INT TERM
  log "Tank Arena: http://127.0.0.1:$PORT/ (Ctrl-C to stop)"
  wait "$server"
}

case "$COMMAND" in
  install) install ;;
  deploy) install; start ;;
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  run) run ;;
  logs) tail -n 50 -f "$INSTANCE/logs/server.log" "$INSTANCE/logs/clients.log" ;;
  update)
    git -C "$SRC" pull --ff-only
    install
    if pid_alive "$INSTANCE/logs/server.pid"; then stop; start; fi
    ;;
  *) die "Usage: bash deploy/tank.sh [deploy|install|start|stop|restart|status|run|logs|update]" ;;
esac

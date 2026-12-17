# Jingdong deployment runtime

> 通用部署、源码/实例分离和一键安装请以 [`DEPLOY.md`](DEPLOY.md) 为准；本文记录特定生产主机的历史运行环境。

The working copy is `/home/jingdong/apps/tank`. The public control room is `https://huchq.cn:10004`, the read-only audience entry is `https://huchq.cn:10004/spectator`, and the complete manual is served at `/USER_GUIDE.md`.

## Processes

The C++17 server is compiled with `make all`. Replay frames are stored as compact JSON strings instead of nested JSON object trees. A single background replay worker parses and writes completed replays outside the fixed-tick game loop; viewer snapshots are serialized once per tick for all viewers and skipped entirely when no viewer is connected. Python wheels required by `aiohttp` are extracted locally into `.runtime/`; `run.sh` adds that directory to `PYTHONPATH`. The launcher starts eight independent Python carriers: GPT, Claude, Gemini, DeepSeek, Qwen, Kimi, Grok, and Copilot. The first four enter by default; the panel or `/api/roster` selects any 2–8 without restarting carriers.

There is no preparation phase. Automatic start is enabled by default. A completed match saves its replay and permanent records, displays settlement history for ten seconds, and resets to a fresh non-overlapping random map. Use `TANK_AUTO_START=0 bash start.sh` only when a manual Start command is preferred once all selected clients are online.

The optional fortress is a non-player arena hazard. Continuous background music is synthesized in the browser and needs no server-side audio process. Caddy continues to proxy the internal C++ listener on port 8000; no route changes are required.

## Start and stop

```bash
cd /home/jingdong/apps/tank
bash start.sh
bash stop.sh
```

Runtime logs and PID state are under `logs/`. Stopping terminates the launcher, server, and AI child processes together.

## Rebuild and test

```bash
make all
make unit
PYTHONPATH="$PWD/.runtime" make integration
```

For browser verification, use a machine with Playwright installed and set `ARENA_URL` when testing the public HTTPS endpoint.

## Persistent files

- `config/roster.json`: eight hosted names and the active 2–8 player subset;
- `config/strategies.json`: all players' current Python code and switches;
- `config/match.json`: validated match parameters;
- `data/stats.json`: permanent name-keyed career records;
- `data/history.json`: newest 20 structured settlements;
- `replays/`: completed-match replay files.

Preserve `config/` and `data/` during deployment. `.runtime/`, `build/`, `logs/`, generated `data/` records, and replay files are excluded from source control. Vendored C++ dependencies under `third_party/` require no Boost installation.

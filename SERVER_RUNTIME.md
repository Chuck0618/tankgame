# Jingdong deployment runtime

The working copy is intended for `/home/jingdong/apps/tank`.

The server is compiled from C++17 source with `make all`. Python's system installation on the host does not provide pip, so the wheels required by `aiohttp` are extracted locally into `.runtime/`. `run.sh` adds that directory to `PYTHONPATH` before starting the four clients.

## Start

```bash
cd /home/jingdong/apps/tank
bash start.sh
```

The complete user and API manual is `public/USER_GUIDE.md`, publicly available at `https://huchq.cn:10004/USER_GUIDE.md`.

The public viewer is exposed through Caddy at `https://huchq.cn:10004`. The read-only audience entry is `https://huchq.cn:10004/spectator`. The internal C++ listener remains on port 8000.

To keep the match in the waiting state until a viewer presses Start, use `TANK_AUTO_START=0 bash start.sh`. Otherwise the default launcher stays in the preparation phase until Start; use `TANK_AUTO_START=1` to start when all four clients are connected.

## Stop

```bash
bash stop.sh
```

The stop script terminates the launcher, server, and AI child processes. Runtime logs and PID state are under `logs/`.

## Rebuild and test

```bash
make all
make test
```

`.runtime/`, `build/`, `logs/`, `data/stats.json`, and generated replay files are excluded from source control. Player rankings persist in `data/stats.json`, and the roster persists in `config/roster.json`. The vendored C++ dependencies are under `third_party/` and require no Boost installation.

# Jingdong production runtime

生产服务只部署在 jingdong；本地 checkout 仅用于开发、策略修改和测试。

## Topology

```text
GitHub main
  → /home/jingdong/apps/tank/                 source checkout (read-only at runtime)
  → /home/jingdong/apps/tank-instance/        writable runtime instance
      config/  data/  logs/  .venv/  presets/
      replays -> /mnt/nfs/tankgame/replays   NFS capacity storage

https://huchq.cn:10004 → Caddy → 127.0.0.1:8000
```

The public control room is `https://huchq.cn:10004`; the read-only audience entry is
`https://huchq.cn:10004/spectator`. Caddy needs no route changes.

## One-command operations

Run on jingdong:

```bash
cd /home/jingdong/apps/tank
bash deploy/jingdong.sh deploy    # install and start
bash deploy/jingdong.sh update    # git pull, rebuild, restart if running
bash deploy/jingdong.sh status
bash deploy/jingdong.sh logs
bash deploy/jingdong.sh stop
```

`deploy/jingdong.sh` sets `TANK_INSTANCE=/home/jingdong/apps/tank-instance`,
`TANK_HOST=127.0.0.1`, `TANK_PORT=8000`, and
`TANK_REPLAYS_DIR=/mnt/nfs/tankgame/replays`. Override `TANK_PORT=8001` for a
staging instance before production cutover.

## Persistent files

- `config/roster.json`: hosted names and the active 2–8 player subset;
- `config/strategies.json`: current player code and custom-preset metadata;
- `config/match.json`: validated match parameters;
- `data/stats.json` and `data/history.json`: permanent records;
- `/mnt/nfs/tankgame/replays/`: completed-match replay files.

Back up `config/` and `data/` before migration. Runtime writes never go into the
source checkout, so `git status` remains clean. `replays/` is the only large data
set and lives on NFS; source code deliberately stays on the local disk because it
is tiny and should not depend on NFS availability.

## Rebuild and test

```bash
make all
make unit
.venv/bin/python tests/integration.py   # local development checkout
```

The integration suite uses its own temporary directory, canonical carriers and
port 8011; it does not touch the production instance.

## Recovery

If a release fails, restore the previous Git commit and rebuild, or restore the
saved `config/` and `data/` from `/mnt/nfs/tankgame/backups/`. The Caddy public
endpoint can remain unchanged throughout recovery.

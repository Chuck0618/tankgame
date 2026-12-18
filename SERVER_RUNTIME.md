# Jingdong production runtime

生产服务只部署在 jingdong；本地 checkout 仅用于开发、策略修改和测试。

## Topology

```text
GitHub main
  → /home/jingdong/apps/tank/                 source checkout (read-only at runtime)
  → /home/jingdong/apps/tank-instance/        writable runtime instance
      config/  data/  logs/  .venv/  presets/
      replays/                                local gzip replay storage, 10 GB cap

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
`TANK_HOST=127.0.0.1`, `TANK_PORT=8000`, and explicitly selects local replay storage.
Override `TANK_PORT=8001` for a staging instance before production cutover.

The first update after the NFS era replaces only the `replays` symlink with a local
directory. Existing files under `/mnt/nfs/tankgame/replays/` are neither imported nor
deleted. They remain a cold archive, and old history entries may report that their replay
is unavailable. New matches never write to NFS.

## Persistent files

- `config/roster.json`: hosted names and the active 2–8 player subset;
- `config/strategies.json`: current player code and custom-preset metadata;
- `config/match.json`: validated match parameters, including `replay_storage_gb: 10`;
- `data/stats.json` and `data/history.json`: permanent records;
- `replays/replay-*.json.gz`: completed-match replays on jingdong's local disk.

Replays are compressed as they are written by the existing background replay thread.
The HTTP replay endpoints transparently return plain JSON, so the browser API is unchanged.
`/api/replays/latest` resolves the newest catalog ID and no longer writes a duplicate
`latest.json`. Capacity pruning counts actual compressed bytes and always keeps the newest
replay. Both `.json` and `.json.gz` archives remain readable, and `training.dataset`
accepts both encodings.

Back up `config/` and `data/` before migration. Runtime writes never go into the
source checkout, so `git status` remains clean. Replays are now the only large data set
inside the instance and are capped at 10 GB on disk; source code remains on the local disk.

## Rebuild and test

```bash
make all
make unit
.venv/bin/python tests/integration.py   # local development checkout
.venv/bin/python -m training.test_dataset_io
```

The integration suite uses its own temporary directory, canonical carriers and
port 8011; it does not touch the production instance. It verifies compressed creation,
legacy JSON reads, latest/by-ID HTTP equivalence, and the absence of a duplicate
`latest.json`.

## Recovery

If a release fails, restore the previous Git commit and rebuild, or restore the
saved `config/` and `data/` from `/mnt/nfs/tankgame/backups/`. For a pre-gzip binary,
decompress local `.json.gz` files to `.json` first; the two HTTP responses are otherwise
identical. The Caddy public endpoint can remain unchanged throughout recovery.

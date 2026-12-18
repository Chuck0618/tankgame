# Neural Network Training Pipeline

The neural tank plays through the real C++ arena; nothing about the game physics is
emulated in Python. Training runs offline; production serving is a tiny ONNX model.

```text
replays/*.json ──training.dataset──▶ (state, action) samples ──training.bc──▶ bc checkpoint
       │                                                                    │
       └── training/env.py fast lockstep arena (--seed --fast --no-replay) ─┤
                                                                            ▼
                     training.ppo league self-play (frozen opponents) ──▶ league checkpoint
                                                                            │
                             training.export_onnx ──▶ clients.nn (production slot)
```

## Observations and fairness

`training/features.py` is the single encoder shared by dataset, trainer, evaluator and
the deployed client. It rebuilds the ego view from global replay snapshots exactly as
the live `STATE_UPDATE` does; `training/test_parity.py` asserts bit-identical encodings.
Hidden-phase ghosts are deliberately invisible (the filtered `enemies` view), so the
network never sees information the hand-written strategies lack.

## Engine training switches

```bash
build/tank-server --port 8010 --seed 42 --fast --no-replay
```

* `--seed` makes map, spawns and ghost phases reproducible; paired evaluations are exact.
* `--fast` steps as soon as every AI replies for the frame (~30x real time measured,
  200 ms watchdog so a stalled client cannot deadlock the arena).
* `--no-replay` skips disk persistence; results arrive via the viewer snapshot stream.

Defaults unchanged means production behaviour is byte-identical.

## Pipeline commands

```bash
# 1. dataset from the newest replays, only trajectories of successful teachers
.venv/bin/python -m training.dataset --teachers 阿满,老王,Chuck --limit 800 \
    --out /tmp/opencode/bc-data/ds1.npz

# 2. behaviour cloning (CPU torch, ~1 min/epoch for 1.6M samples)
.venv/bin/python -m training.bc --data /tmp/opencode/bc-data/ds1.npz \
    --out /tmp/opencode/bc-data/bc-v1.pt --epochs 8

# 3. seat-rotated matchup against the hand-written baselines
.venv/bin/python -m training.evaluate \
    --agents nn=bc:/tmp/opencode/bc-data/bc-v1.pt,am=preset:阿满,lw=preset:老王,ck=preset:Chuck \
    --matches 60 --parallel 4

# 4. PPO league fine-tuning, warm-started from BC, growing opponent pool
.venv/bin/python -m training.ppo --init /tmp/opencode/bc-data/bc-v1.pt \
    --out /tmp/opencode/ppo-league/league-v1.pt --matches 4000 --parallel 3

# 5. export + deploy as a real arena slot (models live in the instance dir)
.venv/bin/python -m training.export_onnx --ckpt /tmp/opencode/ppo-league/league-v1.pt \
    --out /tmp/opencode/ppo-league/tank-v1.onnx
python -m clients.nn --server ws://127.0.0.1:8000/ws/ai --name Chuck \
    --model /home/jingdong/apps/tank-instance/models/tank-v1.onnx
```

## Validation gates before any production swap

1. `training/test_fast_env.py` — deterministic replays and control divergence.
2. `training/test_parity.py` — live vs replay encodings identical; `training/test_dataset_io.py`
   covers plain/gzip replay I/O compatibility.
3. `tests/integration.py` + `make unit` — production defaults untouched.
4. `training/evaluate.py` — learner must beat 阿满 on ≥100 rotated matches
   (points average and win rate, ±standard error) before touching a jingdong slot.

Training dependencies are deliberately **not** in the production `requirements.txt`:
see `training/requirements.txt`; the arena host only needs `onnxruntime` for clients.nn.

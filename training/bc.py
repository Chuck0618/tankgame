"""Behaviour-cloning trainer (CPU torch) over replay datasets built by training.dataset.

Splitting is by match id, never by frame, so the validation set contains whole unseen
matches. The fire head is heavily imbalanced (~5% positive frames), so it uses a
capped positive-class weight instead of collapsing to always-no-fire.

Usage:
    .venv/bin/python -m training.bc --data /tmp/opencode/bc-data/ds1.npz \
        --out /tmp/opencode/bc-data/bc-v1.pt --epochs 6
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from training.dataset import build_window, window_index
from training.features import WINDOW
from training.model import FEATURE_VERSION, TankNet


def evaluate(net: TankNet, obs: np.ndarray, idx: np.ndarray, move: np.ndarray, fire: np.ndarray,
             batch: int, window: int) -> dict:
    move_correct = fire_correct = fire_pos = fire_true_pos = 0
    loss_total = 0.0
    with torch.no_grad():
        for start in range(0, len(move), batch):
            part = np.arange(start, min(start + batch, len(move)))
            x = torch.from_numpy(build_window(obs, idx, part, window))
            y_move = torch.from_numpy(move[part].astype(np.int64))
            y_fire = torch.from_numpy(fire[part].astype(np.int64))
            move_logits, fire_logits, _ = net(x)
            loss = (F.cross_entropy(move_logits, y_move, reduction="sum")
                    + F.cross_entropy(fire_logits, y_fire, reduction="sum"))
            loss_total += float(loss)
            predicted_move = move_logits.argmax(-1).numpy()
            predicted_fire = fire_logits.argmax(-1).numpy()
            move_correct += int((predicted_move == move[part]).sum())
            fire_correct += int((predicted_fire == fire[part]).sum())
            truth = fire[part] == 1
            fire_pos += int(predicted_fire.sum())
            fire_true_pos += int(((predicted_fire == 1) & truth).sum())
    n = max(1, len(move))
    return {"loss": loss_total / n, "move_acc": move_correct / n, "fire_acc": fire_correct / n,
            "fire_precision": fire_true_pos / max(1, fire_pos),
            "fire_recall": fire_true_pos / max(1, int((fire == 1).sum()))}


def main() -> int:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch", type=int, default=1024)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--entity", type=int, default=32)
    parser.add_argument("--threads", type=int, default=24)
    parser.add_argument("--val-matches", type=int, default=60)
    parser.add_argument("--window", type=int, default=WINDOW)
    options = parser.parse_args()

    torch.set_num_threads(options.threads)
    data, idx = window_index(options.data, options.window)
    obs, move, fire, match = data["obs"], data["move"], data["fire"], data["match"]
    print(f"samples {len(move):,}  matches {len(np.unique(match))}  window {options.window}", flush=True)

    rng = np.random.default_rng(7)
    matches = np.unique(match)
    rng.shuffle(matches)
    holdout = set(matches[: options.val_matches].tolist())
    is_val = np.isin(match, list(holdout))
    train_index = np.flatnonzero(~is_val)
    val_index = np.flatnonzero(is_val)
    rng.shuffle(train_index)
    print(f"train {len(train_index):,}  val {len(val_index):,}", flush=True)

    positives = max(1, int(fire[train_index].sum()))
    fire_weight = torch.tensor([1.0, float(np.clip(len(train_index) / positives - 1.0, 1.0, 5.0))])
    print(f"fire positives {positives:,} -> pos weight {float(fire_weight[1]):.1f}", flush=True)

    net = TankNet(hidden=options.hidden, entity=options.entity, window=options.window)
    print(f"parameters {sum(p.numel() for p in net.parameters()):,}", flush=True)
    optimiser = torch.optim.AdamW(net.parameters(), lr=options.lr, weight_decay=1e-4)

    history = []
    best = {"loss": float("inf")}
    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for epoch in range(1, options.epochs + 1):
        started = time.monotonic()
        net.train()
        running = 0.0
        for start in range(0, len(train_index), options.batch):
            part = train_index[start:start + options.batch]
            x = torch.from_numpy(build_window(obs, idx, part, options.window))
            y_move = torch.from_numpy(move[part].astype(np.int64))
            y_fire = torch.from_numpy(fire[part].astype(np.int64))
            move_logits, fire_logits, _ = net(x)
            loss = (F.cross_entropy(move_logits, y_move)
                    + F.cross_entropy(fire_logits, y_fire, weight=fire_weight))
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            optimiser.step()
            running += float(loss.detach()) * len(part)
        val = evaluate(net, obs, idx[val_index], move[val_index], fire[val_index],
                       options.batch, options.window)
        record = {"epoch": epoch, "train_loss": running / len(train_index), **val,
                  "seconds": round(time.monotonic() - started, 1)}
        history.append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
        if val["loss"] < best["loss"]:
            best = val | {"epoch": epoch}
            torch.save({"model": net.state_dict(), "hidden": options.hidden,
                        "entity": options.entity, "window": options.window,
                        "feature_version": FEATURE_VERSION,
                        "data": str(options.data), "val": best, "history": history}, out)
    print(f"best epoch {best['epoch']} loss {best['loss']:.4f} -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

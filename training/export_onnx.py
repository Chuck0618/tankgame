"""Export a trained TankNet checkpoint to ONNX for the production clients.nn runtime.

The exported graph takes the flat observation vector and emits move/fire logits
(value head is training-only). Parity between torch and onnxruntime is asserted.

Usage:
    .venv/bin/python -m training.export_onnx --ckpt /tmp/opencode/bc-data/bc-v1.pt \
        --out /tmp/opencode/bc-data/tank-v1.onnx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch

from training.features import OBS_DIM
from training.model import FEATURE_VERSION, TankNet


def main() -> int:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--ckpt", required=True)
    parser.add_argument("--out", required=True)
    options = parser.parse_args()

    bundle = torch.load(options.ckpt, map_location="cpu", weights_only=False)
    net = TankNet(hidden=bundle.get("hidden", 64), entity=bundle.get("entity", 32),
                  window=bundle.get("window", 1))
    net.load_state_dict(bundle["model"])
    net.eval()

    class PolicyHead(torch.nn.Module):
        def forward(self, obs):
            move_logits, fire_logits, _ = net(obs)
            return move_logits, fire_logits

    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sample = torch.zeros(1, OBS_DIM * net.window)
    torch.onnx.export(PolicyHead(), sample, str(out), input_names=["obs"],
                      output_names=["move_logits", "fire_logits"],
                      dynamic_axes={"obs": {0: "batch"}}, opset_version=18)

    # torch>=2.16 may externalise weights to <out>.data; deployment ships one file.
    import onnx

    model = onnx.load(str(out))
    onnx.save(model, str(out))
    for extra in [p for p in out.parent.glob(out.name + ".*") if p != out]:
        extra.unlink()

    import onnxruntime as ort

    def random_observation(rng) -> np.ndarray:
        """Synthetic but realistic ego window: bounded coords, sparse entity masks,
        random match-start padding on the left, mirroring WindowBuffer at runtime."""
        from training.features import (BULLET_DIM, ENEMY_DIM, MAX_BULLETS, MAX_ENEMIES,
                                       MAX_WALLS, ME_DIM, WALL_DIM)

        def frame() -> np.ndarray:
            parts = [rng.uniform(-1.0, 1.0, ME_DIM).astype(np.float32)]
            for cap, dim in ((MAX_ENEMIES, ENEMY_DIM), (MAX_BULLETS, BULLET_DIM),
                             (MAX_WALLS, WALL_DIM)):
                count = int(rng.integers(0, cap + 1))
                grid = np.zeros((cap, dim), dtype=np.float32)
                grid[:count, :-1] = rng.uniform(-1.0, 1.0, (count, dim - 1))
                grid[:count, -1] = 1.0  # "valid" marker channel
                parts.append(grid.reshape(-1))
            return np.concatenate(parts)

        history = [frame() for _ in range(int(rng.integers(1, net.window + 1)))]
        pad = [np.zeros(OBS_DIM, dtype=np.float32)] * (net.window - len(history))
        return np.concatenate(pad + history)[None, :].astype(np.float32)

    session = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(3)
    for _ in range(32):
        obs = random_observation(rng)
        with torch.no_grad():
            torch_out = [t.numpy() for t in net(torch.from_numpy(obs))[:2]]
        ort_out = session.run(None, {"obs": obs})
        for a, b in zip(torch_out, ort_out):
            # fp32 graph reordering reaches ~3e-4 on dense synthetic inputs; the
            # deployment contract is identical argmax actions plus close logits.
            assert np.abs(a - b).max() < 1e-3, "onnx parity failed"
            assert (a.argmax(-1) == b.argmax(-1)).all(), "onnx argmax policy differs"
    parameters = sum(p.numel() for p in net.parameters())
    print(f"exported {out} ({out.stat().st_size / 1e6:.1f} MB, {parameters:,} parameters, "
          f"feature {FEATURE_VERSION}) torch/onnx parity ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Parity test: replay-snapshot encoding must equal live STATE_UPDATE encoding.

Runs one fast match, records the viewer snapshot stream and, through instrumented
policies, the exact ego payloads the AI clients receive. The encoder outputs for the
same frame must match to float precision, otherwise imitation data would train a
model that sees something different from the deployed client.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.env import CANONICAL, make_workspace, play_match, random_policy  # noqa: E402
from training.evaluate import preset_policy  # noqa: E402
from training.features import encode_snapshot, encode_state  # noqa: E402


def main() -> int:
    captured: dict[str, dict[int, np.ndarray]] = {name: {} for name in CANONICAL}

    def instrument(name: str, base):
        def policy(state: dict) -> dict:
            captured[name][state["frame_id"]] = encode_state(state)
            return base(state)
        return policy

    policies = {}
    preset_names = ["阿满", "老王", "Chuck"]
    for index, name in enumerate(CANONICAL[:3]):
        policies[name] = instrument(name, preset_policy(preset_names[index]))
    for index, name in enumerate(CANONICAL[3:]):
        policies[name] = instrument(name, random_policy(700 + index))

    outcome = asyncio.run(play_match(policies, seed=991, match_seconds=25.0,
                                     workspace=make_workspace("parity")))
    frames = {snap["frame_id"]: snap for snap in outcome["frames"] if snap["status"] == "running"}
    checked = 0
    for name, per_frame in captured.items():
        assert per_frame, f"{name} never acted"
        for frame_id, live in per_frame.items():
            snapshot = frames.get(frame_id)
            if snapshot is None:
                continue
            tank = next((t for t in snapshot["tanks"] if t["name"] == name), None)
            if tank is None or not tank.get("alive"):
                continue
            rebuilt = encode_snapshot(snapshot, tank["id"])
            assert rebuilt is not None
            if not np.array_equal(live.astype(np.float32), rebuilt.astype(np.float32)):
                delta = np.abs(live.astype(np.float32) - rebuilt.astype(np.float32))
                index = int(delta.argmax())
                raise SystemExit(f"MISMATCH {name} frame {frame_id} dim {index}: "
                                 f"live={live[index]} rebuilt={rebuilt[index]}")
            checked += 1
    print(f"parity verified: {checked} live/replay encodings identical across "
          f"{sum(len(v) for v in captured.values())} observations, {len(CANONICAL)} tanks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

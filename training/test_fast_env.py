"""Fast-mode determinism and speed checks for training/env.py.

Runs the same seed twice with identical scripted policies (must replay identically)
and a third run with different policies (must diverge). Also reports the simulation
speed-up versus the real-time 50 ms cadence.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.env import CANONICAL, make_workspace, play_match, random_policy  # noqa: E402

SIM_SECONDS = 20.0  # 20 simulated seconds prove replay equality quickly


def policies(offset: int) -> dict:
    return {name: random_policy(1000 + index + offset) for index, name in enumerate(CANONICAL)}


def main() -> int:
    started = time.monotonic()
    first = play_match_sync(policies(0), seed=7, workspace_label="det-a")
    second = play_match_sync(policies(0), seed=7, workspace_label="det-b")
    control = play_match_sync(policies(1), seed=7, workspace_label="det-c")
    wall = time.monotonic() - started
    assert first["result"] == second["result"], "match result diverged under identical seed"
    assert first["digest"] == second["digest"], "frame stream diverged under identical seed"
    assert control["digest"] != first["digest"], "identical digest under different policies"
    frames = first["frames_count"]
    simulated = sum(0.05 for snap in first["frames"] if snap["status"] == "running")
    per_match = wall / 3
    rate = simulated / per_match
    print(f"deterministic replay verified: {frames} frames, digest {first['digest'][:16]}")
    print(f"control run diverged as expected; winner: {first['result'].get('winner_name')}")
    print(f"speed: {per_match:.2f}s wall per {simulated:.0f}s simulated ({rate:.1f}x real time)")
    return 0


def play_match_sync(policy: dict, *, seed: int, workspace_label: str) -> dict:
    return asyncio.run(play_match(policy, seed=seed, match_seconds=SIM_SECONDS,
                                  workspace=make_workspace(workspace_label)))


if __name__ == "__main__":
    raise SystemExit(main())

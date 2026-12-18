"""Build behaviour-cloning datasets from historical replays.

Pairing rule: snapshot F is the observation a client sees; the action taken from it is
recorded by the engine in snapshot F+1 as ``last_action``/``last_fire`` per tank. Only
alive tanks that were actually broadcasting are kept, and only whole trajectories of
teachers whose final placement earned at least --min-points, so imitation targets play
that actually won things rather than dying early.

Usage:
    .venv/bin/python -m training.dataset --teachers 阿满,老王,Chuck --limit 800 \
        --out /tmp/opencode/bc-data/ds1.npz
"""
from __future__ import annotations

import argparse
import gzip
import json
import multiprocessing as mp
from pathlib import Path

import numpy as np

from training.features import MOVE_INDEX, OBS_DIM, WINDOW, encode_snapshot

DEFAULT_REPLAYS = Path(__file__).resolve().parents[1] / "replays"


def replay_id(path) -> int:
    """Return the nanosecond ID from either replay-ID.json or replay-ID.json.gz."""
    name = Path(path).name
    for suffix in (".json.gz", ".json"):
        if name.startswith("replay-") and name.endswith(suffix):
            return int(name[7:-len(suffix)])
    raise ValueError(f"not a replay filename: {name}")


def load_replay(path) -> dict:
    """Read both legacy plain JSON and the current gzip-at-rest replay format."""
    path = Path(path)
    if path.name.endswith(".json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def window_index(path: str, window: int = WINDOW):
    """Index matrix for windowed observations: idx[i, k] = row of the frame k steps back.

    -1 marks padding at episode starts, mirroring the left zero-padding of the runtime
    WindowBuffer (oldest frame on the left, newest on the right).
    """
    data = np.load(path)
    obs, match, frame = data["obs"], data["match"], data["frame"]
    tank = data["tank"] if "tank" in data else None
    n = len(match)
    new_ep = np.ones(n, dtype=bool)
    same = (match[1:] == match[:-1]) & (frame[1:] == frame[:-1] + 1)
    if tank is not None:
        same &= tank[1:] == tank[:-1]
    new_ep[1:] = ~same
    segment_start = np.maximum.accumulate(np.where(new_ep, np.arange(n), 0))
    position = np.arange(n) - segment_start
    idx = np.full((n, window), -1, dtype=np.int32)
    for k in range(window):
        valid = np.flatnonzero(position >= k)
        idx[valid, k] = valid - k
    return data, idx


def build_window(obs: np.ndarray, idx: np.ndarray, part: np.ndarray, window: int) -> np.ndarray:
    """Assemble float32 windowed batches from raw frames plus the index matrix."""
    dim = obs.shape[1]
    out = np.zeros((len(part), window * dim), dtype=np.float32)
    for k in range(window):
        sources = idx[part, k]
        valid = sources >= 0
        if valid.any():
            out[valid, (window - 1 - k) * dim:(window - k) * dim] = obs[sources[valid]]
    return out


def extract(args: tuple) -> dict | None:
    path, teachers, min_points = args
    try:
        replay = load_replay(path)
        standings = {row["name"]: row for row in replay["result"]["standings"]}
        frames = replay["snapshots"]
        if len(frames) < 30:
            return None
        match_id = replay_id(path) % (2 ** 31)
        out_obs, out_move, out_fire, out_tank, out_match, out_frame = [], [], [], [], [], []
        used_teachers = []
        for tank_index, teacher in enumerate(teachers):
            row = standings.get(teacher)
            if not row or row.get("points", 0) < min_points:
                continue
            used_teachers.append(teacher)
            for current, following in zip(frames, frames[1:]):
                me = next((t for t in current["tanks"] if t["name"] == teacher), None)
                acted = next((t for t in following["tanks"] if t["name"] == teacher), None)
                if me is None or acted is None or not me.get("alive"):
                    continue
                vector = encode_snapshot(current, me["id"])
                if vector is None:
                    continue
                out_obs.append(vector.astype(np.float16))
                out_move.append(MOVE_INDEX.get(acted.get("last_action", "STAY"), 8))
                out_fire.append(1 if acted.get("last_fire") else 0)
                out_tank.append(tank_index)
                out_match.append(match_id)
                out_frame.append(current["frame_id"])
        if not used_teachers:
            return None
        return {"path": str(path), "teachers": used_teachers,
                "obs": np.stack(out_obs), "move": np.asarray(out_move, dtype=np.uint8),
                "fire": np.asarray(out_fire, dtype=np.uint8),
                "tank": np.asarray(out_tank, dtype=np.uint8),
                "match": np.asarray(out_match, dtype=np.int32),
                "frame": np.asarray(out_frame, dtype=np.int32)}
    except Exception as error:  # A corrupt historical replay must not kill the batch job.
        print(f"skip {path}: {error}", flush=True)
        return None


def main() -> int:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--replays", default=str(DEFAULT_REPLAYS))
    parser.add_argument("--teachers", default="阿满,老王,Chuck")
    parser.add_argument("--limit", type=int, default=800, help="newest matching files to scan")
    parser.add_argument("--min-points", type=int, default=1, help="teacher placement points cutoff")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--out", required=True)
    options = parser.parse_args()

    teachers = [name for name in options.teachers.split(",") if name]
    # If a migration left both encodings of one match, prefer the gzip copy and
    # never count its trajectory twice.
    by_id = {}
    for pattern in ("replay-*.json", "replay-*.json.gz"):
        for path in Path(options.replays).glob(pattern):
            by_id[replay_id(path)] = path
    files = sorted(by_id.values(), key=replay_id, reverse=True)
    jobs = [(path, teachers, options.min_points) for path in files[: options.limit]]
    print(f"scanning {len(jobs)} replays with teachers {teachers}", flush=True)

    chunks = []
    with mp.Pool(options.workers) as pool:
        for done, chunk in enumerate(pool.imap_unordered(extract, jobs, chunksize=4), 1):
            if chunk:
                chunks.append(chunk)
            if done % 100 == 0:
                print(f"{done}/{len(jobs)} files, {len(chunks)} used", flush=True)
    if not chunks:
        print("no usable samples found")
        return 1

    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out,
        obs=np.concatenate([c["obs"] for c in chunks]),
        move=np.concatenate([c["move"] for c in chunks]),
        fire=np.concatenate([c["fire"] for c in chunks]),
        tank=np.concatenate([c["tank"] for c in chunks]),
        match=np.concatenate([c["match"] for c in chunks]),
        frame=np.concatenate([c["frame"] for c in chunks]),
        teachers=np.asarray(teachers),
    )
    total = sum(len(c["move"]) for c in chunks)
    moves = np.concatenate([c["move"] for c in chunks])
    fires = np.concatenate([c["fire"] for c in chunks])
    print(f"matches used: {len(chunks)}  samples: {total}  obs_dim: {OBS_DIM}")
    print(f"move distribution: {np.bincount(moves, minlength=9).tolist()}")
    print(f"fire rate: {fires.mean():.3f}")
    for index, teacher in enumerate(teachers):
        count = int((np.concatenate([c['tank'] for c in chunks]) == index).sum())
        print(f"  {teacher}: {count} samples, from {sum(teacher in c['teachers'] for c in chunks)} matches")
    print(f"saved -> {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

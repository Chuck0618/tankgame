"""PPO self-play league trainer driving the fast lockstep environment.

One episode is one learner seat in one fast match. Rewards are attributed client-side
from ego-state deltas (kills, deaths, hp loss) plus terminal placement points read
from the match result, which keeps the C++ engine completely training-agnostic.
Opponents rotate through a frozen pool (BC seed, older snapshots, hand presets,
random) so the learner cannot loop-exploit its own copies.

Usage (warm-start from behaviour cloning):
    .venv/bin/python -m training.ppo --init /tmp/opencode/bc-data/bc-v1.pt \
        --out /tmp/opencode/ppo-league/league-v1.pt --matches 4000 --parallel 3
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import queue
import sys
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.distributions import Categorical

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.env import CANONICAL, MOVES, free_port, make_workspace, play_match  # noqa: E402
from training.evaluate import build_policy  # noqa: E402
from training.features import WindowBuffer, encode_state, fire_target  # noqa: E402
from training.model import FEATURE_VERSION, TankNet, load_policy  # noqa: E402

GAMMA, LAMBDA, CLIP, VALUE_COEF = 0.995, 0.95, 0.2, 0.5


@lru_cache(maxsize=32)
def frozen_policy(spec: str):
    """Pool policies (presets, frozen checkpoints) load once, not once per match."""
    return build_policy(spec, seed=4242)


class LearnerEpisode:
    """Collects one seat's trajectory while acting through the shared learner net."""

    def __init__(self, net: TankNet, name: str, seed: int):
        self.net, self.name = net, name
        self.buffer = WindowBuffer(getattr(net, "window", 1))
        self.rng = np.random.default_rng(seed)
        self.prev = None
        self.rows: list[tuple] = []      # obs, move_a, fire_a, logp, value
        self.rewards: list[float] = []
        self.alive = True

    def __call__(self, state: dict) -> dict:
        me = state["me"]
        reward = 0.0
        if self.prev is not None:
            killed = me["kills"] - self.prev["kills"]
            died = me["deaths"] - self.prev["deaths"]
            hp_lost = max(0, self.prev["hp"] - me["hp"])
            reward = 2.0 * killed - 1.5 * died - 0.01 * hp_lost
        else:
            died = False
        reward -= self._ghost_pressure(state)
        self.prev = {"kills": me["kills"], "deaths": me["deaths"], "hp": me["hp"]}
        if not self.alive:
            return {"move": "STAY", "fire": False, "target_id": None}
        obs = self.buffer.push(state)
        x = torch.from_numpy(obs[None, :])
        with torch.no_grad():
            move_logits, fire_logits, value = self.net(x)
        move_dist, fire_dist = Categorical(logits=move_logits[0]), Categorical(logits=fire_logits[0])
        move_a, fire_a = move_dist.sample(), fire_dist.sample()
        self.rows.append((obs, int(move_a), int(fire_a),
                          float(move_dist.log_prob(move_a) + fire_dist.log_prob(fire_a)),
                          float(value[0])))
        self.rewards.append(reward)
        if died:
            self.alive = False  # Terminal: placement points land on this last row at finish().
        fire = bool(int(fire_a))
        return {"move": MOVES[int(move_a)], "fire": fire,
                "target_id": fire_target(state) if fire else None}

    @staticmethod
    def _ghost_pressure(state: dict) -> float:
        """Dense shaping: solid ghosts are instant kills (300 dmg vs 80 hp), steer early."""
        me = state["me"]
        pressure = 0.0
        for entity in state.get("enemies", []):
            if not str(entity.get("id", "")).startswith("GHOST"):
                continue
            weight = {"solid": 1.0, "fade_in": 0.5, "fade_out": 0.25}.get(entity.get("phase"), 0.0)
            if not weight:
                continue
            distance = math.hypot(entity["x"] - me["x"], entity["y"] - me["y"])
            if distance < 90.0:
                pressure += 0.06 * weight * (1.0 - distance / 90.0)
        return pressure

    def finish(self, points: int):
        """Terminal: credit placement points at the last acted frame, then run GAE."""
        if not self.rows:
            return None
        self.rewards[-1] += float(points)
        advantages, returns = np.zeros(len(self.rows)), np.zeros(len(self.rows))
        last = 0.0
        for index in reversed(range(len(self.rows))):
            reward = self.rewards[index]
            next_value = 0.0 if index == len(self.rows) - 1 else self.rows[index + 1][4]
            delta = reward + GAMMA * next_value - self.rows[index][4]
            last = delta + GAMMA * LAMBDA * last
            advantages[index] = last
            returns[index] = advantages[index] + self.rows[index][4]
        advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-6)
        return {"obs": np.stack([row[0] for row in self.rows]),
                "move": np.asarray([row[1] for row in self.rows], dtype=np.int64),
                "fire": np.asarray([row[2] for row in self.rows], dtype=np.int64),
                "old_logp": np.asarray([row[3] for row in self.rows], dtype=np.float32),
                "adv": advantages.astype(np.float32), "ret": returns.astype(np.float32),
                "points": int(points), "name": self.name}


def save(net: TankNet, options, path: Path, extra: dict | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = {"model": net.state_dict(), "hidden": options.hidden, "entity": options.entity,
              "window": getattr(net, "window", 1), "feature_version": FEATURE_VERSION,
              "kind": "ppo"}
    bundle.update(extra or {})
    torch.save(bundle, path)


async def match_job(index, options, net, pool_specs, warm_specs, ready: asyncio.Queue, semaphore):
    async with semaphore:
        policies: dict = {}
        learner_seats = [CANONICAL[(seat + index) % len(CANONICAL)] for seat in options.learner_seats]
        episodes = {}
        for seat in learner_seats:
            episode = LearnerEpisode(net, seat, seed=options.seed_base + 31 * index)
            policies[seat] = episodes[seat] = episode
        specs = warm_specs if index < options.warm_matches else pool_specs
        cursor = 0
        for seat in CANONICAL:
            if seat in policies:
                continue
            spec = specs[(index + cursor) % len(specs)]
            policies[seat] = (build_policy(spec, seed=options.seed_base + 977 * index + cursor)
                              if spec.startswith("random:") else frozen_policy(spec))
            cursor += 1
        outcome = await play_match(policies, seed=options.seed_base + index,
                                   match_seconds=options.match_seconds, record=False,
                                   workspace=make_workspace(f"ppo-{index}-{free_port()}"))
        standings = {row["name"]: row for row in outcome["result"]["standings"]}
        payload = {"points": {}}
        for seat, episode in episodes.items():
            row = standings[seat]
            episode_rows = episode.finish(row["points"])
            payload["points"][seat] = row["points"]
            payload["winner"] = outcome["result"].get("winner_name")
            if episode_rows:
                await ready.put(episode_rows)
        return payload


async def rollout(options, net, pool_specs, warm_specs, ready: asyncio.Queue, stop: asyncio.Event):
    semaphore = asyncio.Semaphore(options.parallel)
    index = 0
    inflight = set()
    while not stop.is_set():
        while len(inflight) < options.parallel and index < options.matches:
            inflight.add(asyncio.create_task(
                match_job(index, options, net, pool_specs, warm_specs, ready, semaphore)))
            index += 1
        if not inflight:
            break
        await asyncio.wait(inflight, return_when=asyncio.FIRST_COMPLETED)
        inflight = {task for task in inflight if not task.done()}
    for task in inflight:
        task.cancel()
    stop.set()


def ppo_update(net, optimiser, batch, options):
    x = torch.from_numpy(batch["obs"])
    move, fire = torch.from_numpy(batch["move"]), torch.from_numpy(batch["fire"])
    old_logp, adv, ret = torch.from_numpy(batch["old_logp"]), torch.from_numpy(batch["adv"]), torch.from_numpy(batch["ret"])
    totals = {"policy": 0.0, "value": 0.0, "entropy": 0.0, "kl": 0.0}
    accumulated = 0
    size = options.mini_batch
    for _ in range(options.update_epochs):
        order = torch.randperm(len(move))
        stop = False
        for start in range(0, len(order), size):
            part = order[start:start + size]
            move_logits, fire_logits, value = net(x[part])
            move_dist, fire_dist = Categorical(logits=move_logits), Categorical(logits=fire_logits)
            logp = move_dist.log_prob(move[part]) + fire_dist.log_prob(fire[part])
            ratio = torch.exp(logp - old_logp[part])
            surrogate = torch.min(ratio * adv[part],
                                  ratio.clamp(1 - CLIP, 1 + CLIP) * adv[part])
            policy_loss = -surrogate.mean()
            value_loss = F.smooth_l1_loss(value, ret[part])
            entropy = (move_dist.entropy() + fire_dist.entropy()).mean()
            loss = policy_loss + VALUE_COEF * value_loss - options.entropy_coef * entropy
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 0.5)
            optimiser.step()
            with torch.no_grad():
                kl = float((old_logp[part] - logp).mean())
            totals["policy"] += float(policy_loss) * len(part)
            totals["value"] += float(value_loss) * len(part)
            totals["entropy"] += float(entropy) * len(part)
            totals["kl"] += abs(kl) * len(part)
            accumulated += len(part)
            if abs(kl) > 0.02:
                stop = True
                break
        if stop:
            break
    n = max(1, accumulated)
    return {key: totals[key] / n for key in ("policy", "value", "entropy", "kl")}


async def main(options) -> int:
    torch.set_num_threads(options.threads)
    net = TankNet(hidden=options.hidden, entity=options.entity)
    if options.init:
        bundle = torch.load(options.init, map_location="cpu", weights_only=False)
        net = TankNet(hidden=options.hidden, entity=options.entity, window=bundle.get("window", 1))
        net.load_state_dict(bundle["model"])
        print(f"warm start from {options.init} (window {net.window})", flush=True)
    pool_specs = [item.split("=", 1)[-1] for item in options.opponents.split(",")]
    warm_specs = [item.split("=", 1)[-1] for item in options.warm_opponents.split(",") if item]
    out_dir = Path(options.out).parent
    optimiser = torch.optim.AdamW(net.parameters(), lr=options.lr)
    ready: asyncio.Queue = asyncio.Queue(maxsize=64)
    stop = asyncio.Event()
    rollout_task = asyncio.create_task(rollout(options, net, pool_specs, warm_specs, ready, stop))

    episodes, points_log, started, matches_done = [], [], time.monotonic(), 0
    while not (stop.is_set() and ready.empty()):
        try:
            episode = await asyncio.wait_for(ready.get(), timeout=1.0)
        except asyncio.TimeoutError:
            continue
        episodes.append(episode)
        points_log.append(episode["points"])
        if len(episodes) < options.batch_episodes:
            continue
        batch = {key: np.concatenate([episode[key] for episode in episodes])
                 for key in ("obs", "move", "fire", "old_logp", "adv", "ret")}
        episodes = []
        metrics = ppo_update(net, optimiser, batch, options)
        matches_done += 1
        mean_points = float(np.mean(points_log[-options.batch_episodes:])) if points_log else 0.0
        elapsed = time.monotonic() - started
        print(json.dumps({"updates": matches_done, "episodes_samples": int(batch["adv"].shape[0]),
                          "learner_points": round(mean_points, 2), "elapsed_s": round(elapsed),
                          **{key: round(value, 4) for key, value in metrics.items()}}), flush=True)
        checkpoint = out_dir / f"league-{matches_done:04d}.pt"
        save(net, options, checkpoint)
        if matches_done % options.snapshot_every == 0:
            pool_specs.append(f"bc:{checkpoint}")  # league grows with frozen snapshots
            if len(pool_specs) > options.pool_size:
                pool_specs = pool_specs[:1] + pool_specs[-options.pool_size:]
    final = Path(options.out)
    save(net, options, final, {"updates": matches_done, "opponents": pool_specs})
    print(f"saved final league policy -> {final}", flush=True)
    rollout_task.cancel()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--init", default="", help="BC or league checkpoint to warm start from")
    parser.add_argument("--out", required=True)
    parser.add_argument("--matches", type=int, default=4000)
    parser.add_argument("--parallel", type=int, default=3)
    parser.add_argument("--match-seconds", type=float, default=45.0)
    parser.add_argument("--seed-base", type=int, default=90000)
    parser.add_argument("--learner-seats", default="0,1,2", help="CANONICAL seat indices run by the learner")
    parser.add_argument("--opponents", default="preset:阿满,preset:老王,preset:Chuck,random:x")
    parser.add_argument("--warm-opponents", default="", help="easier pool for the first --warm-matches")
    parser.add_argument("--warm-matches", type=int, default=0)
    parser.add_argument("--entropy-coef", type=float, default=0.02)
    parser.add_argument("--pool-size", type=int, default=5)
    parser.add_argument("--snapshot-every", type=int, default=15)
    parser.add_argument("--batch-episodes", type=int, default=24)
    parser.add_argument("--mini-batch", type=int, default=1024)
    parser.add_argument("--update-epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--entity", type=int, default=32)
    parser.add_argument("--threads", type=int, default=8)
    cli = parser.parse_args()
    cli.learner_seats = [int(value) for value in cli.learner_seats.split(",")]
    if cli.init and not cli.opponents.startswith("bc:"):
        cli.opponents = f"bc:{cli.init}," + cli.opponents
    raise SystemExit(asyncio.run(main(cli)))

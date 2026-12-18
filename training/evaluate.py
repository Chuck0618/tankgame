"""Seat-rotating matchup evaluation on the fast lockstep environment.

Agents rotate through the eight seats match by match to cancel spawn bias; unused
seats get seeded random fillers so every run stays a full eight-tank brawl. Reports
mean points, win rate and top-two rate per agent with standard errors.

Usage:
    .venv/bin/python -m training.evaluate \
        --agents nn=bc:/tmp/opencode/bc-data/bc-v1.pt,am=preset:阿满,lw=preset:老王 \
        --matches 40 --parallel 4
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import math
import os
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clients.sandbox import SAFE_BUILTINS, validate_strategy_code  # noqa: E402
from training.env import CANONICAL, MOVES, play_match, random_policy  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRESET_SOURCE = Path(os.environ.get("TANK_STRATEGIES_FILE", ROOT / "config" / "strategies.example.json"))


def preset_policy(name: str, seed: int = 1234):
    """Run a trusted panel strategy from the example config with a seeded rng."""
    config = json.loads(PRESET_SOURCE.read_text(encoding="utf-8"))
    entry = config["players"].get(name)
    if not entry or not entry.get("code"):
        raise KeyError(f"no code for player '{name}' in {PRESET_SOURCE}")
    code = entry["code"]
    validate_strategy_code(code)
    namespace = {"__builtins__": SAFE_BUILTINS, "math": math, "random": random.Random(seed)}
    exec(code, namespace)
    decide = namespace["decide"]

    def policy(state: dict) -> dict:
        result = decide(state)
        return result if isinstance(result, dict) else {}

    return policy


def bc_policy(checkpoint: str, seed: int = 1234):
    from training.model import load_policy

    _, policy = load_policy(checkpoint)
    return policy


def build_policy(spec: str, seed: int):
    kind, _, target = spec.partition(":")
    if kind == "bc":
        return bc_policy(target, seed)
    if kind == "preset":
        return preset_policy(target, seed)
    if kind == "random":
        return random_policy(seed)
    if kind == "randomfire":
        return random_policy(seed, fire=True)
    raise ValueError(f"unknown policy spec: {spec}")


def parse_agents(raw: str) -> dict:
    agents = {}
    for item in raw.split(","):
        label, _, spec = item.partition("=")
        agents[label.strip()] = spec.strip()
    return agents


async def run(options, agents: dict) -> list:
    labels = list(agents)
    jobs = []
    for match in range(options.matches):
        policies, mapping = {}, {}
        for index, label in enumerate(labels):
            seat = CANONICAL[(index + match) % len(CANONICAL)]
            policies[seat] = build_policy(agents[label], seed=options.seed_base + 7 * match + index)
            mapping[seat] = label
        for seat in CANONICAL:
            if seat not in policies:
                policies[seat] = random_policy(options.seed_base + 991 * match + hash(seat) % 97)
        jobs.append((match, policies, mapping))

    semaphore = asyncio.Semaphore(options.parallel)
    results = []

    async def one(match, policies, mapping):
        async with semaphore:
            workspace = None
            outcome = await play_match(policies, seed=options.seed_base + match,
                                       match_seconds=options.match_seconds, record=False,
                                       workspace=workspace)
            return match, outcome, mapping

    results = await asyncio.gather(*(one(*job) for job in jobs))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--agents", required=True, help="label=spec pairs, spec bc:/preset:/random:")
    parser.add_argument("--matches", type=int, default=40)
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--match-seconds", type=float, default=90.0)
    parser.add_argument("--seed-base", type=int, default=5000)
    parser.add_argument("--report", default="", help="optional jsonl output for per-match detail")
    options = parser.parse_args()
    agents = parse_agents(options.agents)

    outcomes = asyncio.run(run(options, agents))
    stats = defaultdict(lambda: {"points": [], "wins": [], "top2": [], "kills": []})
    lines = []
    for match, outcome, mapping in outcomes:
        standings = {row["name"]: row for row in outcome["result"]["standings"]}
        record = {"match": match, "winner": outcome["result"].get("winner_name")}
        for seat, label in mapping.items():
            row = standings[seat]
            stats[label]["points"].append(row["points"])
            stats[label]["wins"].append(1 if row["placement"] == 1 else 0)
            stats[label]["top2"].append(1 if row["placement"] in (1, 2) else 0)
            stats[label]["kills"].append(row["kills"])
            record[label] = {"points": row["points"], "placement": row["placement"], "kills": row["kills"]}
        lines.append(record)

    print(f"matches: {options.matches}  match_seconds: {options.match_seconds}")
    for label, data in sorted(stats.items(), key=lambda kv: -statistics.mean(kv[1]["points"])):
        points, wins = data["points"], data["wins"]
        error = statistics.stdev(points) / len(points) ** 0.5 if len(points) > 1 else 0.0
        print(f"{label:>10}: points {statistics.mean(points):.2f}±{error:.2f}  "
              f"win {100 * statistics.mean(wins):.0f}%  top2 {100 * statistics.mean(data['top2']):.0f}%  "
              f"kills {statistics.mean(data['kills']):.2f}")
    if options.report:
        Path(options.report).write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines),
                                        encoding="utf-8")
        print(f"report -> {options.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

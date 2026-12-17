"""Lockstep fast training environment driving the real C++ arena server.

The server runs with --fast --no-replay --seed: every step executes as soon as all
AI clients have replied for the current frame, so matches run at simulation speed
with no wall-clock pacing, and a fixed seed plus fixed policies replays identically.
Nothing touches the repository or production instance directories: each run owns a
temporary workspace directory holding its config, data and logs.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import random
import shutil
import socket
import subprocess
import time
from pathlib import Path

import aiohttp

from training.features import fire_target

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ["GPT", "Claude", "Gemini", "DeepSeek", "Qwen", "Kimi", "Grok", "Copilot"]
MOVES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY")
BASE = Path("/tmp/opencode/tank-env")
DIGEST_FIELDS = ("frame_id", "status", "time_left", "tanks", "bullets", "walls", "ghosts", "events")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def random_policy(seed: int, fire: bool = False):
    """Deterministic scripted filler policy.

    Default fillers move randomly but never shoot: auto-aim makes shooting fillers
    superhuman hunters, which distorts both league training and matchup evaluation.
    """

    rng = random.Random(seed)

    def policy(state: dict) -> dict:
        move = rng.choice(MOVES)
        want_fire = fire and rng.random() < 0.35
        target = fire_target(state) if want_fire else None
        return {"move": move, "fire": bool(target), "target_id": target}

    return policy


def make_workspace(label: str) -> Path:
    workspace = BASE / label
    (workspace / "config").mkdir(parents=True, exist_ok=True)
    (workspace / "data").mkdir(exist_ok=True)
    (workspace / "replays").mkdir(exist_ok=True)
    public = workspace / "public"
    if not public.exists():
        public.symlink_to(ROOT / "public")
    presets = workspace / "presets"
    if not presets.exists():
        presets.symlink_to(ROOT / "presets")
    shutil.copy(ROOT / "config" / "match.example.json", workspace / "config" / "match.json")
    shutil.copy(ROOT / "config" / "strategies.example.json", workspace / "config" / "strategies.json")
    roster = {"names": CANONICAL, "active": CANONICAL}
    (workspace / "config" / "roster.json").write_text(json.dumps(roster), encoding="utf-8")
    return workspace


def frame_digest(frames: list) -> str:
    """Hash engine-owned snapshot fields so wall-clock bookkeeping never leaks in."""
    digest = hashlib.sha256()
    for snap in frames:
        core = {key: snap.get(key) for key in DIGEST_FIELDS}
        digest.update(json.dumps(core, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return digest.hexdigest()


async def _wait_port(port: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            await writer.wait_closed()
            return
        except OSError:
            await asyncio.sleep(0.05)
    raise TimeoutError(f"tank-server did not open port {port}")


async def _ai_client(session, base: str, name: str, policy) -> None:
    async with session.ws_connect(f"{base}/ws/ai") as ws:
        await ws.send_json({"type": "HELLO", "ai_name": name})
        tank_id = None
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                continue
            data = message.json()
            kind = data.get("type")
            if kind == "WELCOME":
                tank_id = data.get("tank_id")
            elif kind == "STATE_UPDATE" and tank_id:
                try:
                    action = policy(data) or {}
                except Exception as error:  # Same fallback contract as the production mock client.
                    print(f"{name} policy error: {error}", flush=True)
                    action = {}
                await ws.send_json({
                    "type": "ACTION_REPLY", "tank_id": tank_id, "frame_id": data["frame_id"],
                    "action": {"move": action.get("move", "STAY"), "fire": action.get("fire") is True,
                               "target_id": action.get("target_id")},
                })


async def _viewer_client(session, base: str, frames: list, result: dict, done: asyncio.Event,
                         record: bool) -> None:
    async with session.ws_connect(f"{base}/ws/viewer") as ws:
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                continue
            snap = message.json()
            if snap.get("type") != "GAME_SNAPSHOT":
                continue
            if record:
                frames.append(snap)
            if snap.get("status") == "ended" and snap.get("result") and not done.is_set():
                result.update(snap["result"])
                done.set()
                return


async def play_match(policies: dict, *, seed: int, match_seconds: float = 90.0,
                     names=None, record: bool = True, extra_args=(), timeout: float = 900.0,
                     workspace: Path | None = None) -> dict:
    """Run one complete fast-mode match; returns result, recorded frames and digest."""
    names = list(names or CANONICAL)
    workspace = Path(workspace) if workspace else make_workspace(f"run-{seed}-{free_port()}")
    # config/match.json wins over CLI flags in the server, so it defines the match length here.
    match_file = workspace / "config" / "match.json"
    match_cfg = json.loads(match_file.read_text(encoding="utf-8"))
    match_cfg["match_seconds"] = match_seconds
    match_file.write_text(json.dumps(match_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    port = free_port()
    command = [str(ROOT / "build" / "tank-server"), "--host", "127.0.0.1", "--port", str(port),
               "--seed", str(seed), "--fast", "--no-replay", *extra_args]
    with (workspace / "server.log").open("wb") as log:
        server = subprocess.Popen(command, cwd=workspace, stdout=log, stderr=subprocess.STDOUT)
    frames: list = []
    result: dict = {}
    started = time.monotonic()
    try:
        await _wait_port(port, 10.0)
        done = asyncio.Event()
        base = f"ws://127.0.0.1:{port}"
        async with aiohttp.ClientSession() as session:
            tasks = [asyncio.create_task(_ai_client(session, base, name, policies[name]))
                     for name in names]
            tasks.append(asyncio.create_task(_viewer_client(session, base, frames, result, done, record)))
            try:
                await asyncio.wait_for(done.wait(), timeout)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
    return {"result": result, "frames": frames if record else None, "digest": frame_digest(frames),
            "frames_count": len(frames), "seed": seed, "seconds": time.monotonic() - started}


def run_match(policies: dict, **kwargs) -> dict:
    """Blocking convenience wrapper for scripts and notebooks."""
    return asyncio.run(play_match(policies, **kwargs))

"""Independent AI process. Custom files only need decide(state) -> action."""
from __future__ import annotations

import argparse
import asyncio
import copy
import importlib.util
import hashlib
import math
import random
from pathlib import Path
from typing import Any, Callable

import aiohttp

Action = dict[str, Any]


def fallback() -> Action:
    return {"move": "STAY", "fire": False, "target_id": None}


def toward(me: dict, enemy: dict) -> str:
    dx, dy = enemy["x"] - me["x"], enemy["y"] - me["y"]
    ns = "N" if dy < 0 else "S"
    ew = "E" if dx > 0 else "W"
    if abs(dx) > abs(dy) * 2.2:
        return ew
    if abs(dy) > abs(dx) * 2.2:
        return ns
    return ns + ew if ew in ("E", "W") else ns


def threat_move(state: dict) -> str | None:
    me = state["me"]
    for bullet in state.get("bullets", []):
        rx, ry = me["x"] - bullet["x"], me["y"] - bullet["y"]
        vx, vy = bullet["vx"], bullet["vy"]
        speed2 = vx * vx + vy * vy
        if speed2 <= 0:
            continue
        time = (rx * vx + ry * vy) / speed2
        if time < 0 or time > 0.7:
            continue
        closest_x = bullet["x"] + vx * time
        closest_y = bullet["y"] + vy * time
        if math.hypot(me["x"] - closest_x, me["y"] - closest_y) < 65:
            if abs(vx) > abs(vy):
                return "N" if me["y"] < state["map_height"] / 2 else "S"
            return "E" if me["x"] < state["map_width"] / 2 else "W"
    return None


def decide(state: dict, rng: random.Random | None = None, strategy: dict | None = None) -> Action:
    if strategy is not None and strategy.get("mode") == "code":
        if not strategy.get("enabled", True):
            return fallback()
        result = compile_strategy_code(strategy.get("code", ""))(copy.deepcopy(state))
        if not isinstance(result, dict):
            return fallback()
        if not strategy.get("fire", True):
            result = dict(result); result["fire"] = False
        return result
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive")]
    if not me.get("alive") or not enemies:
        return fallback()
    if strategy is not None and not strategy.get("enabled", True):
        return fallback()
    target = min(enemies, key=lambda enemy: enemy.get("distance", float("inf")))
    nodes = strategy.get("nodes") if strategy is not None else None
    if nodes is None:
        move = threat_move(state)
        if move is None:
            if rng is not None and state["frame_id"] % 18 == 0:
                move = rng.choice(["N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY"])
            else:
                move = toward(me, target)
    else:
        move = "STAY"
        for node in nodes:
            if node == "dodge":
                candidate = threat_move(state)
                if candidate is not None:
                    move = candidate
                    break
            elif node == "chase":
                move = toward(me, target)
                break
            elif node == "orbit":
                dx, dy = target["x"] - me["x"], target["y"] - me["y"]
                move = toward(me, {"x": me["x"] - dy, "y": me["y"] + dx})
                break
            elif node == "keep_distance":
                if target.get("distance", float("inf")) < 200:
                    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
                    move = toward(me, {"x": me["x"] - dx, "y": me["y"] - dy})
                    break
            elif node == "random" and state["frame_id"] % 18 == 0:
                choices = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY"]
                move = rng.choice(choices) if rng is not None else choices[(state["frame_id"] // 18) % len(choices)]
                break
            elif node == "stay":
                move = "STAY"
                break
    can_fire = bool(me.get("cooldown_ready")) and (strategy is None or strategy.get("fire", True))
    return {"move": move, "fire": can_fire, "target_id": target["id"]}


_code_cache = {"digest": "", "function": None}


def compile_strategy_code(code: str) -> Callable[[dict], Action]:
    """Compile trusted player code once per source revision in this client process."""
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    if _code_cache["digest"] == digest and callable(_code_cache["function"]):
        return _code_cache["function"]
    namespace = {"math": math, "random": random}
    exec(code, namespace)
    function = namespace.get("decide")
    if not callable(function):
        raise TypeError("Code mode requires a callable decide(state)")
    _code_cache.update(digest=digest, function=function)
    return function


def load_decide(path: str | None) -> Callable[[dict], Action]:
    if not path:
        return decide
    file = Path(path).resolve()
    spec = importlib.util.spec_from_file_location("tank_arena_custom_strategy", file)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load strategy: {file}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = getattr(module, "decide", None)
    if not callable(function):
        raise TypeError("The custom strategy must define callable decide(state)")
    return function


async def run_client(server: str, name: str, function: Callable, random_moves: bool, custom: bool) -> None:
    rng = random.Random(name) if random_moves else None
    strategy_config = None
    delay = 0.5
    while True:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(server, heartbeat=20) as ws:
                    await ws.send_json({"type": "HELLO", "ai_name": name})
                    tank_id = None
                    async for message in ws:
                        if message.type != aiohttp.WSMsgType.TEXT:
                            continue
                        data = message.json()
                        if data.get("type") == "WELCOME":
                            tank_id = data["tank_id"]
                            strategy_config = data.get("strategy", strategy_config)
                            print(f"{name} connected as {tank_id}", flush=True)
                            delay = 0.5
                        elif data.get("type") == "STRATEGY_CONFIG":
                            strategy_config = data.get("config", strategy_config)
                            print(f"{name} strategy updated: {strategy_config}", flush=True)
                        elif data.get("type") == "STATE_UPDATE" and tank_id:
                            try:
                                # A deep copy protects the transport buffer from custom code.
                                state_copy = copy.deepcopy(data)
                                if custom:
                                    result = function(state_copy)
                                else:
                                    result = function(state_copy, rng, strategy_config)
                                content = result.get("action", result) if isinstance(result, dict) else {}
                                if not isinstance(content, dict):
                                    content = {}
                            except Exception as error:
                                print(f"{name} strategy error: {error}", flush=True)
                                content = fallback()
                            reply = {"type": "ACTION_REPLY", "tank_id": tank_id,
                                     "frame_id": data["frame_id"],
                                     "action": {"move": content.get("move", "STAY"),
                                                "fire": content.get("fire") is True,
                                                "target_id": content.get("target_id")}}
                            await ws.send_json(reply)
        except (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError) as error:
            print(f"{name} disconnected: {error}; reconnecting", flush=True)
        await asyncio.sleep(delay)
        delay = min(5.0, delay * 1.7)


def main() -> None:
    parser = argparse.ArgumentParser(description="Independent Tank Arena AI client")
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws/ai")
    parser.add_argument("--name", required=True)
    parser.add_argument("--module", help="Python file exporting decide(state)")
    parser.add_argument("--random-moves", action="store_true")
    args = parser.parse_args()
    function = load_decide(args.module)
    try:
        asyncio.run(run_client(args.server, args.name, function, args.random_moves, bool(args.module)))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

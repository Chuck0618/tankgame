"""Independent AI process using Python code supplied by the control panel."""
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

try:
    from clients.sandbox import SAFE_BUILTINS, validate_strategy_code
except ImportError:  # direct execution as scripts/mock-style entry
    from sandbox import SAFE_BUILTINS, validate_strategy_code

Action = dict[str, Any]


def fallback() -> Action:
    return {"move": "STAY", "fire": False, "target_id": None}


_code_cache = {"digest": "", "function": None}


def compile_strategy_code(code: str) -> Callable[[dict], Action]:
    """Compile trusted player code once per source revision in this client process."""
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    if _code_cache["digest"] == digest and callable(_code_cache["function"]):
        return _code_cache["function"]
    # Panel code is untrusted: validate first, then run in a sanitized namespace.
    validate_strategy_code(code)
    namespace = {"__builtins__": SAFE_BUILTINS, "math": math, "random": random}
    exec(code, namespace)
    function = namespace.get("decide")
    if not callable(function):
        raise TypeError("A Python strategy requires a callable decide(state)")
    _code_cache.update(digest=digest, function=function)
    return function


def run_strategy(state: dict, strategy: dict | None) -> Action:
    if not strategy:
        return fallback()
    if not strategy.get("enabled", True):
        return fallback()
    result = compile_strategy_code(strategy.get("code", ""))(state)
    if not isinstance(result, dict):
        return fallback()
    if not strategy.get("fire", True):
        result = dict(result)
        result["fire"] = False
    return result


def load_decide(path: str | None) -> Callable[[dict], Action]:
    if not path:
        return run_strategy
    file = Path(path).resolve()
    validate_strategy_code(file.read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location("tank_arena_custom_strategy", file)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load strategy: {file}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = getattr(module, "decide", None)
    if not callable(function):
        raise TypeError("The custom strategy must define callable decide(state)")
    return function


async def run_client(server: str, name: str, function: Callable, custom: bool) -> None:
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
                            name = data.get("ai_name", name)
                            strategy_config = data.get("strategy", strategy_config)
                            print(f"{name} connected as {tank_id}", flush=True)
                            delay = 0.5
                        elif data.get("type") == "STRATEGY_CONFIG":
                            strategy_config = data.get("config", strategy_config)
                            print(f"{name} strategy updated: {strategy_config}", flush=True)
                        elif data.get("type") == "STATE_UPDATE" and tank_id:
                            try:
                                state_copy = copy.deepcopy(data)
                                result = function(state_copy) if custom else function(state_copy, strategy_config)
                                content = result.get("action", result) if isinstance(result, dict) else {}
                                if not isinstance(content, dict):
                                    content = {}
                            except Exception as error:
                                print(f"{name} strategy error: {error}", flush=True)
                                content = fallback()
                            await ws.send_json({
                                "type": "ACTION_REPLY", "tank_id": tank_id,
                                "frame_id": data["frame_id"],
                                "action": {"move": content.get("move", "STAY"),
                                           "fire": content.get("fire") is True,
                                           "target_id": content.get("target_id")},
                            })
        except (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError) as error:
            print(f"{name} disconnected: {error}; reconnecting", flush=True)
        await asyncio.sleep(delay)
        delay = min(5.0, delay * 1.7)


def main() -> None:
    parser = argparse.ArgumentParser(description="Independent Tank Arena AI client")
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws/ai")
    parser.add_argument("--name", required=True)
    parser.add_argument("--module", help="Python file exporting decide(state)")
    args = parser.parse_args()
    function = load_decide(args.module)
    try:
        asyncio.run(run_client(args.server, args.name, function, bool(args.module)))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

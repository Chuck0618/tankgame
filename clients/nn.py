"""Production AI client for the trained neural-network policy.

Speaks the standard AI websocket protocol like clients.mock, but decides through an
exported ONNX model instead of panel code: the sandbox cannot host torch, so the NN
plays through this dedicated client while the panel keeps managing slots and history.

Usage:
    python -m clients.nn --server ws://127.0.0.1:8000/ws/ai --name Chuck \
        --model /home/jingdong/apps/tank-instance/models/tank-v1.onnx
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.features import MOVES, OBS_DIM, WindowBuffer, fire_target  # noqa: E402


def build_policy(model_path: str):
    import onnxruntime as ort

    session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
    input_meta = session.get_inputs()[0]
    input_name = input_meta.name
    width = input_meta.shape[1] if isinstance(input_meta.shape[1], int) else OBS_DIM
    buffer = WindowBuffer(max(1, width // OBS_DIM))

    def policy(state: dict) -> dict:
        obs = buffer.push(state)[None, :].astype("float32")
        move_logits, fire_logits = session.run(None, {input_name: obs})[:2]
        fire = bool(int(fire_logits[0].argmax()) == 1)
        return {"move": MOVES[int(move_logits[0].argmax())], "fire": fire,
                "target_id": fire_target(state) if fire else None}

    return policy


async def run(server: str, name: str, policy) -> None:
    delay = 0.5
    while True:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(server, heartbeat=20) as ws:
                    await ws.send_json({"type": "HELLO", "ai_name": name})
                    tank_id = None
                    print(f"{name} nn client connected waiting for slot", flush=True)
                    async for message in ws:
                        if message.type != aiohttp.WSMsgType.TEXT:
                            continue
                        data = message.json()
                        if data.get("type") == "WELCOME":
                            tank_id = data["tank_id"]
                            print(f"{name} nn client bound to {tank_id} "
                                  f"(active={data.get('active')})", flush=True)
                        elif data.get("type") == "STATE_UPDATE" and tank_id:
                            try:
                                content = policy(data) or {}
                            except Exception as error:  # keep the slot alive, same as mock
                                print(f"{name} nn policy error: {error}", flush=True)
                                content = {}
                            await ws.send_json({
                                "type": "ACTION_REPLY", "tank_id": tank_id,
                                "frame_id": data["frame_id"],
                                "action": {"move": content.get("move", "STAY"),
                                           "fire": content.get("fire") is True,
                                           "target_id": content.get("target_id")},
                            })
        except (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError, OSError) as error:
            print(f"{name} nn client disconnected: {error}; reconnecting", flush=True)
        await asyncio.sleep(delay)
        delay = min(5.0, delay * 1.7)


def main() -> None:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--server", default="ws://127.0.0.1:8000/ws/ai")
    parser.add_argument("--name", required=True)
    parser.add_argument("--model", required=True)
    options = parser.parse_args()
    policy = build_policy(options.model)
    asyncio.run(run(options.server, options.name, policy))


if __name__ == "__main__":
    main()

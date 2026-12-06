"""Cold-start four-process AI match and replay integration test."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
PORT = 8011


async def watch_match() -> None:
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"ws://127.0.0.1:{PORT}/ws/viewer") as ws:
            frames = 0
            while True:
                message = await asyncio.wait_for(ws.receive(), timeout=15)
                data = message.json()
                if data.get("type") == "GAME_SNAPSHOT":
                    frames += 1
                    if data["status"] == "ended":
                        assert data["result"] is not None
                        assert len(data["tanks"]) == 4
                        print(f"Match ended at frame {data['frame_id']}; viewer frames={frames}")
                        return


def main() -> None:
    server = None
    clients = None
    try:
        server = subprocess.Popen([
            sys.executable, "-m", "arena.server", "--port", str(PORT),
            "--match-seconds", "3", "--tick-ms", "50",
        ], cwd=ROOT)
        deadline = time.time() + 10
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=1) as response:
                    assert json.load(response)["status"] == "ok"
                break
            except Exception:
                if time.time() > deadline:
                    raise
                time.sleep(0.1)
        clients = subprocess.Popen([
            sys.executable, "-m", "clients.launch", "--server",
            f"ws://127.0.0.1:{PORT}/ws/ai",
        ], cwd=ROOT)
        asyncio.run(watch_match())
        replay = ROOT / "replays" / "latest.json"
        deadline = time.time() + 5
        while not replay.exists() and time.time() < deadline:
            time.sleep(0.1)
        data = json.loads(replay.read_text())
        assert data["format"] == "tank-arena-replay-v1"
        assert len(data["snapshots"]) > 10
        assert len(data["names"]) == 4
        print(f"Replay verified: {len(data['snapshots'])} snapshots")
    finally:
        for process in (clients, server):
            if process is not None and process.poll() is None:
                process.terminate()
        for process in (clients, server):
            if process is not None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    main()

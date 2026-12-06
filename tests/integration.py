"""Cold-start four-process AI match and replay integration test."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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


async def spectator_is_read_only() -> None:
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"ws://127.0.0.1:{PORT}/ws/spectator") as ws:
            first = (await asyncio.wait_for(ws.receive(), timeout=3)).json()
            await ws.send_json({"type": "CONTROL", "command": "restart"})
            second = (await asyncio.wait_for(ws.receive(), timeout=3)).json()
            assert first["status"] == "ended" and second["status"] == "ended"
            assert first["frame_id"] == second["frame_id"]
            print("Spectator control rejection verified")


def main() -> None:
    server = None
    clients = None
    client_output = tempfile.TemporaryFile()
    try:
        server = subprocess.Popen([
            os.environ.get("TANK_SERVER_BIN", str(ROOT / "build" / "tank-server")),
            "--port", str(PORT), "--match-seconds", "3", "--tick-ms", "50", "--auto-start",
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
        ], cwd=ROOT, stdout=client_output, stderr=subprocess.STDOUT)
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
        request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/api/strategies",
            data=json.dumps({"player": "GPT", "config": {"enabled": True, "fire": False,
                "preset": "sentinel", "code": "def decide(state):\n    return {\"move\":\"STAY\",\"fire\":False,\"target_id\":None}\n"}}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=3) as response:
            strategy_response = json.load(response)
        assert strategy_response["ok"] and strategy_response["players"]["GPT"]["preset"] == "sentinel"
        assert "decide(state)" in strategy_response["players"]["GPT"]["code"]
        time.sleep(.3)
        client_output.seek(0)
        client_log = client_output.read().decode()
        assert "GPT strategy updated" in client_log
        print("Strategy API and live WebSocket update verified")
        settings_request = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/api/settings",
            data=json.dumps({"ammo_limit": 2, "ammo_infinite": False, "wall_damage_rate": 7.5,
                             "max_hp": 120, "tank_speed": 150, "bullet_speed": 420,
                             "bullet_cooldown": 0.4, "bullet_damage": 20,
                             "tick_ms": 50, "match_seconds": 10}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(settings_request, timeout=3) as response:
            settings = json.load(response)
        assert settings["ok"] and settings["ammo_limit"] == 2 and settings["wall_damage_rate"] == 7.5
        assert settings["max_hp"] == 120 and settings["tank_speed"] == 150 and settings["bullet_speed"] == 420
        asyncio.run(spectator_is_read_only())
        reset = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/api/settings",
            data=json.dumps({"ammo_limit": 30, "ammo_infinite": False, "wall_damage_rate": 5}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(reset, timeout=3) as response:
            assert json.load(response)["ok"]
        print("Match settings persistence and read-only spectator verified")
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/rankings", timeout=3) as response:
            rankings = json.load(response)
        assert rankings["permanent"] and rankings["identity"] == "name"
        assert len(rankings["players"]) == 4
        assert all(p["matches"] >= 1 and p["wins"] + p["losses"] == p["matches"] for p in rankings["players"])
        rename = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/api/players/rename",
            data=json.dumps({"player": "Claude", "name": "ClaudePrime"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(rename, timeout=3) as response:
            renamed = json.load(response)
        assert renamed["ok"] and "ClaudePrime" in renamed["players"]
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=3) as response:
            assert json.load(response)["connected_ai"] == 4
        restore = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/api/players/rename",
            data=json.dumps({"player": "ClaudePrime", "name": "Claude"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(restore, timeout=3) as response:
            assert json.load(response)["ok"]
        server.terminate(); server.wait(timeout=5)
        server = subprocess.Popen([
            os.environ.get("TANK_SERVER_BIN", str(ROOT / "build" / "tank-server")),
            "--port", str(PORT), "--match-seconds", "3", "--tick-ms", "50", "--auto-start",
        ], cwd=ROOT)
        deadline = time.time() + 10
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/rankings", timeout=1) as response:
                    restarted = json.load(response)
                break
            except Exception:
                if time.time() > deadline: raise
                time.sleep(.1)
        assert restarted["players"] == rankings["players"]
        print("Rename, connected-client preservation, and restart-persistent rankings verified")
    finally:
        client_output.close()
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

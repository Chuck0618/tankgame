"""Cold-start eight-client carrier, active-roster, replay, and restart integration test."""
import asyncio
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
PORT = 8011
BASE = f"http://127.0.0.1:{PORT}"


async def snapshot_until(ws, predicate, timeout=16):
    async def receive():
        while True:
            message = await ws.receive()
            if message.type != aiohttp.WSMsgType.TEXT:
                continue
            data = message.json()
            if data.get("type") == "GAME_SNAPSHOT" and predicate(data):
                return data
    return await asyncio.wait_for(receive(), timeout=timeout)


async def watch_first_match():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{BASE}/ws/viewer") as ws:
            ended = await snapshot_until(ws, lambda data: data["status"] == "ended")
            assert ended["result"] is not None
            assert len(ended["tanks"]) == 4
            assert len(ended["roster"]) == 8
            assert sum(player["connected"] for player in ended["roster"]) == 8
            assert ended["auto_restart_seconds"] == 10
            countdown = await snapshot_until(ws, lambda data: data["status"] == "ended" and data["restart_in"] is not None)
            assert 0 <= countdown["restart_in"] <= 10
            print(f"Match ended at frame {ended['frame_id']}; ten-second countdown={countdown['restart_in']}")
            return ended


async def wait_for_automatic_restart(previous_frame):
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{BASE}/ws/viewer") as ws:
            running = await snapshot_until(
                ws, lambda data: data["status"] == "running" and data["frame_id"] < previous_frame, timeout=16)
            assert len(running["tanks"]) == 4
            assert running["restart_in"] is None
            print(f"Automatic restart verified at fresh frame {running['frame_id']}")


async def pause_and_verify_spectator():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{BASE}/ws/viewer") as viewer:
            await snapshot_until(viewer, lambda data: data["status"] == "running")
            await viewer.send_json({"type": "CONTROL", "command": "pause"})
            paused = await snapshot_until(viewer, lambda data: data["status"] == "paused")
            async with session.ws_connect(f"{BASE}/ws/spectator") as spectator:
                first = await snapshot_until(spectator, lambda data: data["status"] == "paused")
                await spectator.send_json({"type": "CONTROL", "command": "restart"})
                second = await snapshot_until(spectator, lambda data: data["status"] == "paused")
                assert first["frame_id"] == paused["frame_id"] == second["frame_id"]
                return paused


async def current_snapshot():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{BASE}/ws/viewer") as ws:
            return await snapshot_until(ws, lambda _data: True)


def request(path, body=None, expected=200, method=None):
    options = {}
    if body is not None:
        options = {"data": json.dumps(body).encode(), "headers": {"Content-Type": "application/json"},
                   "method": method or "POST"}
    elif method:
        options = {"method": method}
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, **options), timeout=4) as response:
            assert response.status == expected
            return json.load(response)
    except urllib.error.HTTPError as error:
        assert error.code == expected, error
        return json.loads(error.read())


def wait_for_health(work):
    deadline = time.time() + 12
    while True:
        try:
            health = request("/api/health")
            if health["status"] == "ok":
                return health
        except Exception:
            if time.time() > deadline:
                raise
            time.sleep(.1)


def start_server(work):
    return subprocess.Popen([
        os.environ.get("TANK_SERVER_BIN", str(ROOT / "build" / "tank-server")),
        "--port", str(PORT), "--tick-ms", "50", "--auto-start",
    ], cwd=work)


def main():
    server = None
    clients = None
    client_output = tempfile.TemporaryFile()
    with tempfile.TemporaryDirectory(prefix="tank-arena-integration-") as directory:
        work = Path(directory)
        (work / "config").mkdir()
        # Use the canonical eight carriers and built-in strategy defaults, not
        # the production panel's custom roster/code. This keeps the suite hermetic.
        carrier_names = ["GPT", "Claude", "Gemini", "DeepSeek", "Qwen", "Kimi", "Grok", "Copilot"]
        (work / "config" / "roster.json").write_text(json.dumps({
            "names": carrier_names, "active": carrier_names[:4],
        }))
        shutil.copy2(ROOT / "config" / "match.json", work / "config" / "match.json")
        match = json.loads((work / "config" / "match.json").read_text())
        match.update(match_seconds=3, fortress_enabled=False, replay_storage_gb=10)
        (work / "config" / "match.json").write_text(json.dumps(match))
        shutil.copytree(ROOT / "presets", work / "presets")
        (work / "public").symlink_to(ROOT / "public", target_is_directory=True)
        # Legacy plain files remain readable after the compressed storage upgrade.
        legacy = {"format": "tank-arena-replay-v1", "replay_id": 1, "snapshots": [{"frame_id": 1}]}
        (work / "replays").mkdir()
        (work / "replays" / "replay-1.json").write_text(json.dumps(legacy))
        try:
            server = start_server(work)
            wait_for_health(work)
            clients = subprocess.Popen([
                sys.executable, "-m", "clients.launch", "--server", f"ws://127.0.0.1:{PORT}/ws/ai",
                "--names", ",".join(carrier_names),
            ], cwd=ROOT, stdout=client_output, stderr=subprocess.STDOUT)
            ended = asyncio.run(watch_first_match())

            replay_dir = work / "replays"
            deadline = time.time() + 4
            compressed = list(replay_dir.glob("replay-*.json.gz"))
            while not compressed and time.time() < deadline:
                time.sleep(.05)
                compressed = list(replay_dir.glob("replay-*.json.gz"))
            assert len(compressed) == 1
            replay_file = compressed[0]
            with gzip.open(replay_file, "rt", encoding="utf-8") as stream:
                replay = json.load(stream)
            assert replay["format"] == "tank-arena-replay-v1"
            assert len(replay["snapshots"]) > 10 and len(replay["names"]) == 4
            assert not (replay_dir / "latest.json").exists(), "latest must not duplicate a full replay"
            replay_id = replay["replay_id"]
            assert replay_file.name == f"replay-{replay_id}.json.gz"
            # HTTP stays plain JSON and byte-for-byte compatible at the object level.
            assert request("/api/replays/latest") == replay
            assert request(f"/api/replays/{replay_id}") == replay
            assert request("/api/replays/1") == legacy
            print("Gzip replay storage, latest resolution, legacy JSON, and replay-by-ID API verified")

            ranked = request("/api/rankings")
            assert len(ranked["players"]) == 4 and len(ranked["history"]) == 1
            assert ranked["history"][0]["frames"] == ended["frame_id"]
            assert isinstance(ranked["history"][0]["players"], list)
            for player in ranked["history"][0]["players"]:
                assert "points" in player and "placement" in player
                expected = {1: 4, 2: 2, 3: 1}.get(player["placement"], 0)
                assert player["points"] == expected
            points_order = [player["points"] for player in ranked["players"]]
            assert points_order == sorted(points_order, reverse=True)
            assert all(player["name"] != "Central Fortress" for player in ranked["players"])
            print("Replay, permanent records, and structured settlement history verified")

            asyncio.run(wait_for_automatic_restart(ended["frame_id"]))
            asyncio.run(pause_and_verify_spectator())
            print("Read-only spectator cannot restart a paused match")

            strategies = request("/api/strategies")
            assert len(strategies["players"]) == 8 and len(strategies["presets"]) == 16
            assert len({preset["code"] for preset in strategies["presets"]}) == 16
            assert strategies["players"]["Copilot"]["preset"] == "conservative"
            created = request("/api/presets", {"label": "防守 Test",
                "description": "Persistent custom preset test",
                "code": "def decide(state):\n    return {\"move\":\"STAY\",\"fire\":False,\"target_id\":None}\n"})
            assert created["ok"] and next(p for p in created["presets"] if p["id"] == created["preset_id"])["custom"] is True
            assert len(created["presets"]) == 17
            custom_id = created["preset_id"]
            assert custom_id.startswith("防守-test-")
            custom_file = work / "presets" / f"{custom_id}.py"
            assert custom_file.is_file() and "def decide" in custom_file.read_text()
            stored_custom = json.loads((work / "config" / "strategies.json").read_text())["custom_presets"][custom_id]
            assert "code" not in stored_custom and stored_custom["file"] == f"presets/{custom_id}.py"
            request("/api/presets", {"label": "", "code": "def decide(state): pass"}, expected=400)
            settings = request("/api/settings", {
                "ammo_limit": 2, "ammo_infinite": False, "wall_damage_rate": 7.5,
                "max_hp": 120, "tank_speed": 150, "bullet_speed": 420,
                "bullet_cooldown": .4, "bullet_damage": 20, "collision_damage": 200, "tick_ms": 50,
                "match_seconds": 30, "fortress_enabled": True, "fortress_hp": 12000,
                "fortress_cooldown": .3, "fortress_final_cooldown": .4, "fortress_turn_rate": .9,
            })
            assert settings["ok"] and settings["fortress_hp"] == 12000 and settings["fortress_turn_rate"] == .9
            assert settings["fortress_final_cooldown"] == .4
            assert settings["collision_damage"] == 200
            with_fortress = asyncio.run(current_snapshot())
            fortress = next(tank for tank in with_fortress["tanks"] if tank["id"] == "FORT")
            assert fortress["hp"] == fortress["max_hp"] == 12000
            assert fortress["ammo"] is None and fortress["ammo_infinite"]
            assert len([tank for tank in with_fortress["tanks"] if not tank["fortress"]]) == 4

            selected = request("/api/roster", {"active": ["GPT", "Qwen"]})
            assert selected["ok"] and selected["active"] == ["GPT", "Qwen"]
            assert len(selected["players"]) == 8 and selected["active_connected"] == 2
            asyncio.run(pause_and_verify_spectator())
            two = asyncio.run(current_snapshot())
            assert {tank["name"] for tank in two["tanks"] if not tank["fortress"]} == {"GPT", "Qwen"}
            assert next(player for player in two["roster"] if player["name"] == "Qwen")["tank_id"] == "T2"
            assert next(player for player in two["roster"] if player["name"] == "Claude")["tank_id"] is None
            request("/api/roster", {"active": ["GPT"]}, expected=400)

            names = json.loads((work / "config" / "roster.json").read_text())["names"]
            eight = request("/api/roster", {"active": names})
            assert eight["ok"] and len(eight["active"]) == 8
            async def verify_eight():
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(f"{BASE}/ws/viewer") as ws:
                        snap = await snapshot_until(ws, lambda data: len([t for t in data["tanks"] if not t["fortress"]]) == 8)
                        assert len(snap["roster"]) == 8
            asyncio.run(verify_eight())
            request("/api/roster", {"active": ["GPT", "Qwen"]})
            asyncio.run(pause_and_verify_spectator())
            print("Two-, four-, and eight-player entry selection verified with eight carriers online")

            updated = request("/api/strategies", {"player": "Qwen", "config": {
                "enabled": True, "fire": False, "preset": "sentinel",
                "code": "def decide(state):\n    return {\"move\":\"STAY\",\"fire\":False,\"target_id\":None}\n",
            }})
            assert updated["ok"] and updated["players"]["Qwen"]["preset"] == "sentinel"
            assert updated["players"]["Qwen"]["enabled"] is True
            assert updated["players"]["Qwen"]["fire"] is True  # Legacy disable requests are normalized on.
            time.sleep(.3)
            client_output.seek(0)
            assert "Qwen strategy updated" in client_output.read().decode()

            renamed = request("/api/players/rename", {"player": "Claude", "name": "ClaudePrime"})
            assert renamed["ok"] and "ClaudePrime" in renamed["players"]
            health = request("/api/health")
            assert health["connected_ai"] == 8 and health["active_ai"] == 2
            restored = request("/api/players/rename", {"player": "ClaudePrime", "name": "Claude"})
            assert restored["ok"]
            before_restart = request("/api/rankings")
            assert all(player["name"] != "Central Fortress" for player in before_restart["players"])

            server.terminate(); server.wait(timeout=5)
            server = start_server(work)
            deadline = time.time() + 15
            while True:
                health = wait_for_health(work)
                if health["connected_ai"] == 8 and health["active_connected"] == 2:
                    break
                if time.time() > deadline:
                    raise AssertionError(health)
                time.sleep(.1)
            after_restart = request("/api/rankings")
            assert after_restart["players"] == before_restart["players"]
            assert after_restart["history"] == before_restart["history"]
            persisted = request("/api/strategies")
            assert len(persisted["presets"]) == 17
            assert any(preset["id"] == custom_id and preset["custom"] for preset in persisted["presets"])
            deleted = request("/api/presets", {"id": custom_id}, method="DELETE")
            assert deleted["ok"] and len(deleted["presets"]) == 16
            assert not custom_file.exists()
            cleared = request("/api/history/clear", {"confirm": "CLEAR"})
            assert cleared["ok"] and cleared["players"] == [] and cleared["history"] == []
            assert request("/api/rankings")["players"] == []
            print("Custom preset persistence/deletion and confirmed history clearing verified")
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

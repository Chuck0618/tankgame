"""Async WebSocket transport and process-isolated AI match hosting."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

from .engine import Engine, GameConfig


@dataclass(eq=False)
class Peer:
    ws: web.WebSocketResponse
    queue_size: int = 2
    queue: asyncio.Queue = field(init=False)
    sender: asyncio.Task = field(init=False)
    tank_id: str | None = None
    ai_name: str | None = None

    def __post_init__(self) -> None:
        self.queue = asyncio.Queue(maxsize=self.queue_size)
        self.sender = asyncio.create_task(self._send_loop())

    def send(self, message: dict[str, Any]) -> None:
        """Non-blocking bounded send: stale state is discarded under backpressure."""
        if self.queue.full():
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                return
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            pass

    async def _send_loop(self) -> None:
        try:
            while True:
                message = await self.queue.get()
                await self.ws.send_json(message)
        except (asyncio.CancelledError, ConnectionError, RuntimeError):
            pass

    async def close(self) -> None:
        self.sender.cancel()
        try:
            await self.sender
        except asyncio.CancelledError:
            pass
        await self.ws.close()


class ArenaServer:
    def __init__(self, engine: Engine, public: Path, auto_start: bool = True) -> None:
        self.engine = engine
        self.public = public
        self.auto_start = auto_start
        self.ai: dict[str, Peer] = {}
        self.viewers: set[Peer] = set()
        self.inbox: dict[int, dict[str, dict[str, Any]]] = {}
        self.replay_dir = Path("replays")
        self.replay_saved = False
        self.log = logging.getLogger("arena")

    def viewer_snapshot(self) -> dict[str, Any]:
        return self.engine.snapshot()

    def publish_viewers(self, snapshot: dict[str, Any]) -> None:
        for peer in tuple(self.viewers):
            peer.send(snapshot)

    def accept_action(self, peer: Peer, message: dict[str, Any]) -> None:
        if not peer.tank_id or message.get("tank_id") != peer.tank_id:
            return
        frame = message.get("frame_id")
        if not isinstance(frame, int):
            return
        if frame < self.engine.frame_id:
            return
        self.inbox.setdefault(frame, {})[peer.tank_id] = message
        for old in [key for key in self.inbox if key < self.engine.frame_id - 2]:
            self.inbox.pop(old, None)

    async def handle_control(self, peer: Peer, command: str) -> None:
        if command == "start":
            connected = sum(tank.connected for tank in self.engine.tanks)
            if connected >= min(2, len(self.engine.tanks)):
                self.engine.start()
            peer.send({"type": "CONTROL_ACK", "command": command,
                       "ok": self.engine.status == "running"})
        elif command == "pause":
            self.engine.toggle_pause()
        elif command == "restart":
            await self.save_replay_if_needed()
            connected = {tank.name: tank.connected for tank in self.engine.tanks}
            self.engine.reset()
            for tank in self.engine.tanks:
                tank.connected = connected.get(tank.name, False)
            self.replay_saved = False
            if sum(connected.values()) >= min(2, len(connected)):
                self.engine.start()
        peer.send({"type": "CONTROL_ACK", "command": command,
                   "status": self.engine.status})

    async def ai_socket(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=64 * 1024)
        await ws.prepare(request)
        peer = Peer(ws, queue_size=1)
        registered_name = None
        try:
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(message.data)
                except json.JSONDecodeError:
                    continue
                if data.get("type") == "HELLO":
                    name = str(data.get("ai_name", ""))[:40]
                    tank = next((t for t in self.engine.tanks if t.name == name), None)
                    if tank is None:
                        peer.send({"type": "ERROR", "error": "Unknown AI name"})
                        continue
                    if registered_name and registered_name in self.ai:
                        self.ai.pop(registered_name, None)
                    previous = self.ai.get(name)
                    if previous and previous is not peer:
                        await previous.close()
                    peer.ai_name = name
                    peer.tank_id = tank.id
                    registered_name = name
                    self.ai[name] = peer
                    tank.connected = True
                    peer.send({"type": "WELCOME", "protocol": "tank-arena-v1",
                               "tank_id": tank.id, "ai_name": name})
                elif data.get("type") == "ACTION_REPLY":
                    self.accept_action(peer, data)
        finally:
            if registered_name and self.ai.get(registered_name) is peer:
                tank = self.engine.by_id(peer.tank_id or "")
                if tank:
                    tank.connected = False
                self.ai.pop(registered_name, None)
            await peer.close()
        return ws

    async def viewer_socket(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=64 * 1024)
        await ws.prepare(request)
        peer = Peer(ws, queue_size=3)
        self.viewers.add(peer)
        peer.send(self.viewer_snapshot())
        try:
            async for message in ws:
                if message.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(message.data)
                except json.JSONDecodeError:
                    continue
                if data.get("type") == "CONTROL":
                    await self.handle_control(peer, str(data.get("command", "")))
        finally:
            self.viewers.discard(peer)
            await peer.close()
        return ws

    async def save_replay_if_needed(self) -> None:
        if self.engine.status != "ended" or self.replay_saved:
            return
        self.replay_saved = True
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.replay_dir / f"replay-{stamp}.json"
        latest = self.replay_dir / "latest.json"

        def write() -> None:
            payload = json.dumps(self.engine.replay(), ensure_ascii=False,
                                 separators=(",", ":"))
            for path in (target, latest):
                temporary = path.with_suffix(".tmp")
                temporary.write_text(payload, encoding="utf-8")
                temporary.replace(path)

        await asyncio.to_thread(write)
        self.log.info("Replay saved: %s", target)

    async def game_loop(self) -> None:
        while True:
            started = asyncio.get_running_loop().time()
            if self.auto_start and self.engine.status == "waiting" and self.engine.tanks:
                if all(tank.connected for tank in self.engine.tanks):
                    self.engine.start()
            if self.engine.status == "running":
                for peer in tuple(self.ai.values()):
                    if peer.tank_id:
                        peer.send(self.engine.state_for(peer.tank_id))
            frame = self.engine.frame_id
            tick_seconds = self.engine.config.tick_ms / 1000
            await asyncio.sleep(max(0, started + tick_seconds - asyncio.get_running_loop().time()))
            if self.engine.status == "running":
                actions = self.inbox.pop(frame, {})
                snapshot = self.engine.step(actions)
                for key in list(self.inbox):
                    if key <= frame:
                        self.inbox.pop(key, None)
                await self.save_replay_if_needed()
            else:
                snapshot = self.viewer_snapshot()
            self.publish_viewers(snapshot)

    async def health(self, _request: web.Request) -> web.Response:
        return web.json_response({
            "status": "ok", "service": "tank-arena",
            "protocol": "tank-arena-v1", "frame_id": self.engine.frame_id,
            "match_status": self.engine.status,
            "connected_ai": len(self.ai), "viewers": len(self.viewers),
        })

    async def index(self, _request: web.Request) -> web.FileResponse:
        return web.FileResponse(self.public / "index.html")

    async def latest_replay(self, _request: web.Request) -> web.FileResponse | web.Response:
        path = self.replay_dir / "latest.json"
        if not path.exists():
            return web.json_response({"error": "No replay is available yet"}, status=404)
        return web.FileResponse(path)


def create_app(server: ArenaServer) -> web.Application:
    app = web.Application()
    app.router.add_get("/", server.index)
    app.router.add_get("/api/health", server.health)
    app.router.add_get("/api/replays/latest", server.latest_replay)
    app.router.add_get("/ws/ai", server.ai_socket)
    app.router.add_get("/ws/viewer", server.viewer_socket)
    app.router.add_static("/", server.public, name="public")
    async def start_loop(_app: web.Application) -> None:
        _app["game_loop"] = asyncio.create_task(server.game_loop())

    async def stop_loop(app: web.Application) -> None:
        app["game_loop"].cancel()
        try:
            await app["game_loop"]
        except asyncio.CancelledError:
            pass
        await asyncio.gather(*(peer.close() for peer in list(server.viewers) + list(server.ai.values())),
                             return_exceptions=True)

    app.on_startup.append(start_loop)
    app.on_cleanup.append(stop_loop)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Tank Arena authoritative server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--tick-ms", type=int, default=50)
    parser.add_argument("--match-seconds", type=float, default=90)
    parser.add_argument("--bullet-speed", type=float, default=340)
    parser.add_argument("--cooldown", type=float, default=0.55)
    parser.add_argument("--names", default="GPT,Claude,Gemini,DeepSeek")
    parser.add_argument("--no-auto-start", action="store_true")
    args = parser.parse_args()
    names = tuple(name.strip() for name in args.names.split(",") if name.strip())
    if not names:
        parser.error("at least one AI name is required")
    config = GameConfig(tick_ms=args.tick_ms, match_seconds=args.match_seconds,
                        bullet_speed=args.bullet_speed, bullet_cooldown=args.cooldown)
    root = Path(__file__).resolve().parents[1]
    server = ArenaServer(Engine(config=config, names=names), root / "public",
                         auto_start=not args.no_auto_start)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    web.run_app(create_app(server), host=args.host, port=args.port)


if __name__ == "__main__":
    main()

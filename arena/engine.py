"""Authoritative, UI-independent Tank Arena simulation."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

DIRECTIONS = {
    "N": (0, -1), "NE": (1, -1), "E": (1, 0), "SE": (1, 1),
    "S": (0, 1), "SW": (-1, 1), "W": (-1, 0), "NW": (-1, -1),
    "STAY": (0, 0),
}


@dataclass
class GameConfig:
    width: int = 960
    height: int = 600
    tick_ms: int = 50
    match_seconds: float = 90.0
    tank_speed: float = 125.0
    bullet_speed: float = 340.0
    bullet_cooldown: float = 0.55
    bullet_damage: int = 25
    max_hp: int = 100


@dataclass
class Wall:
    x: float
    y: float
    w: float
    h: float


@dataclass
class Tank:
    id: str
    name: str
    x: float
    y: float
    hp: int
    angle: str = "N"
    alive: bool = True
    cooldown: float = 0.0
    kills: int = 0
    deaths: int = 0
    connected: bool = False
    last_action: str = "STAY"
    last_fire: bool = False


@dataclass
class Bullet:
    id: int
    x: float
    y: float
    vx: float
    vy: float
    owner_id: str


@dataclass
class Engine:
    config: GameConfig = field(default_factory=GameConfig)
    names: tuple[str, ...] = ("GPT", "Claude", "Gemini", "DeepSeek")
    tanks: list[Tank] = field(default_factory=list)
    bullets: list[Bullet] = field(default_factory=list)
    walls: list[Wall] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    snapshots: list[dict[str, Any]] = field(default_factory=list)
    frame_id: int = 0
    status: str = "waiting"
    time_left: float = 0.0
    bullet_sequence: int = 0
    match_result: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.walls = self.default_walls()
        spawns = [(70, 70), (890, 70), (70, 530), (890, 530),
                  (480, 80), (480, 520), (80, 300), (880, 300)]
        self.tanks = [Tank(name=name, id=f"T{i + 1}", x=x, y=y,
                           hp=self.config.max_hp)
                      for i, (name, (x, y)) in enumerate(zip(self.names, spawns))]
        self.bullets = []
        self.events = []
        self.snapshots = []
        self.frame_id = 1
        self.status = "waiting"
        self.time_left = self.config.match_seconds
        self.bullet_sequence = 0
        self.match_result = None

    def default_walls(self) -> list[Wall]:
        return [
            Wall(220, 130, 26, 150), Wall(220, 130, 170, 26),
            Wall(710, 320, 26, 150), Wall(566, 444, 170, 26),
            Wall(430, 245, 100, 26), Wall(430, 245, 26, 110),
            Wall(110, 360, 120, 22), Wall(730, 110, 110, 22),
        ]

    def start(self) -> None:
        if self.status == "ended":
            self.reset()
        if self.status == "waiting":
            self.status = "running"

    def toggle_pause(self) -> None:
        if self.status == "running":
            self.status = "paused"
        elif self.status == "paused":
            self.status = "running"

    def by_id(self, tank_id: str) -> Tank | None:
        return next((tank for tank in self.tanks if tank.id == tank_id), None)

    def alive_tanks(self) -> list[Tank]:
        return [tank for tank in self.tanks if tank.alive]

    def tank_dict(self, tank: Tank) -> dict[str, Any]:
        return {
            "id": tank.id, "name": tank.name,
            "x": round(tank.x, 3), "y": round(tank.y, 3),
            "hp": tank.hp, "max_hp": self.config.max_hp,
            "angle": tank.angle, "alive": tank.alive,
            "cooldown_ready": tank.cooldown <= 0,
            "kills": tank.kills, "deaths": tank.deaths,
            "connected": tank.connected,
            "last_action": tank.last_action, "last_fire": tank.last_fire,
        }

    def bullet_dict(self, bullet: Bullet) -> dict[str, Any]:
        return {
            "id": bullet.id, "x": round(bullet.x, 3), "y": round(bullet.y, 3),
            "vx": round(bullet.vx, 3), "vy": round(bullet.vy, 3),
            "owner_id": bullet.owner_id,
        }

    def state_for(self, tank_id: str) -> dict[str, Any]:
        tank = self.by_id(tank_id)
        if tank is None:
            raise KeyError(tank_id)
        enemies = []
        for enemy in self.alive_tanks():
            if enemy.id == tank.id:
                continue
            item = self.tank_dict(enemy)
            item["distance"] = round(math.hypot(enemy.x - tank.x, enemy.y - tank.y), 3)
            enemies.append(item)
        return {
            "type": "STATE_UPDATE", "frame_id": self.frame_id,
            "time_left": round(self.time_left, 3),
            "map_width": self.config.width, "map_height": self.config.height,
            "me": self.tank_dict(tank), "enemies": enemies,
            "bullets": [self.bullet_dict(b) for b in self.bullets],
            "walls": [asdict(wall) for wall in self.walls],
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "type": "GAME_SNAPSHOT", "frame_id": self.frame_id,
            "time_left": round(self.time_left, 3), "status": self.status,
            "map_width": self.config.width, "map_height": self.config.height,
            "walls": [asdict(wall) for wall in self.walls],
            "tanks": [self.tank_dict(tank) for tank in self.tanks],
            "bullets": [self.bullet_dict(b) for b in self.bullets],
            "events": list(self.events),
            "result": self.match_result,
        }

    def _blocked(self, x: float, y: float, half: float = 15) -> bool:
        if x - half < 0 or y - half < 0 or x + half > self.config.width or y + half > self.config.height:
            return True
        return any(x + half > wall.x and x - half < wall.x + wall.w and
                   y + half > wall.y and y - half < wall.y + wall.h for wall in self.walls)

    def move_tank(self, tank: Tank, direction: str) -> None:
        vector = DIRECTIONS.get(direction, DIRECTIONS["STAY"])
        dx, dy = vector
        if dx and dy:
            dx *= math.sqrt(0.5)
            dy *= math.sqrt(0.5)
        dx *= self.config.tank_speed * self.config.tick_ms / 1000
        dy *= self.config.tank_speed * self.config.tick_ms / 1000
        if not self._blocked(tank.x + dx, tank.y + dy):
            tank.x += dx
            tank.y += dy
        elif dx and not self._blocked(tank.x + dx, tank.y):
            tank.x += dx  # Horizontal wall slide.
        elif dy and not self._blocked(tank.x, tank.y + dy):
            tank.y += dy  # Vertical wall slide.
        if direction != "STAY":
            tank.angle = direction

    def fire(self, tank: Tank, target: Tank) -> None:
        dx, dy = target.x - tank.x, target.y - tank.y
        length = math.hypot(dx, dy)
        if length == 0:
            return
        vx = dx / length * self.config.bullet_speed
        vy = dy / length * self.config.bullet_speed
        self.bullet_sequence += 1
        self.bullets.append(Bullet(
            self.bullet_sequence, tank.x + dx / length * 22,
            tank.y + dy / length * 22, vx, vy, tank.id,
        ))
        tank.cooldown = self.config.bullet_cooldown
        self.events.append({"type": "SHOT", "source": tank.id, "target": target.id})

    def _point_blocked(self, x: float, y: float, radius: float = 3) -> bool:
        if x < 0 or y < 0 or x > self.config.width or y > self.config.height:
            return True
        return any(x + radius > wall.x and x - radius < wall.x + wall.w and
                   y + radius > wall.y and y - radius < wall.y + wall.h for wall in self.walls)

    def _bullet_hit(self, bullet: Bullet) -> bool:
        if self._point_blocked(bullet.x, bullet.y):
            self.events.append({"type": "WALL_HIT", "bullet": bullet.id})
            return True
        for tank in self.alive_tanks():
            if tank.id == bullet.owner_id:
                continue
            if abs(bullet.x - tank.x) <= 18 and abs(bullet.y - tank.y) <= 18:
                tank.hp = max(0, tank.hp - self.config.bullet_damage)
                self.events.append({"type": "HIT", "source": bullet.owner_id,
                                    "target": tank.id, "hp": tank.hp})
                if tank.hp == 0:
                    tank.alive = False
                    tank.deaths += 1
                    owner = self.by_id(bullet.owner_id)
                    if owner:
                        owner.kills += 1
                    self.events.append({"type": "DESTROY", "source": bullet.owner_id,
                                        "target": tank.id})
                return True
        return False

    def move_bullets(self) -> None:
        survivors = []
        for bullet in self.bullets:
            distance = math.hypot(bullet.vx, bullet.vy) * self.config.tick_ms / 1000
            steps = max(1, math.ceil(distance / 4))
            hit = False
            for _ in range(steps):
                bullet.x += bullet.vx * self.config.tick_ms / 1000 / steps
                bullet.y += bullet.vy * self.config.tick_ms / 1000 / steps
                if self._bullet_hit(bullet):
                    hit = True
                    break
            if not hit:
                survivors.append(bullet)
        self.bullets = survivors

    def collide_tanks(self) -> None:
        alive = self.alive_tanks()
        for i, first in enumerate(alive):
            for second in alive[i + 1:]:
                if not first.alive or not second.alive:
                    continue
                if abs(first.x - second.x) < 30 and abs(first.y - second.y) < 30:
                    first.alive = second.alive = False
                    first.deaths += 1
                    second.deaths += 1
                    self.events.append({"type": "COLLISION", "tanks": [first.id, second.id]})

    def validate_action(self, tank: Tank, action: dict[str, Any] | None) -> dict[str, Any]:
        fallback = {"move": "STAY", "fire": False, "target_id": None}
        if not tank.alive or not isinstance(action, dict):
            return fallback
        if action.get("frame_id") != self.frame_id:
            return fallback
        content = action.get("action")
        if not isinstance(content, dict):
            return fallback
        move = content.get("move", "STAY")
        if not isinstance(move, str) or move not in DIRECTIONS:
            move = "STAY"
        fire = content.get("fire") is True
        target = self.by_id(content.get("target_id", ""))
        if tank.cooldown > 0 or target is None or not target.alive:
            fire = False
        return {"move": move, "fire": fire, "target": target}

    def step(self, actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        if self.status != "running":
            return self.snapshot()
        self.events = []
        dt = self.config.tick_ms / 1000
        for tank in self.tanks:
            tank.cooldown = max(0, tank.cooldown - dt)
        for tank in self.alive_tanks():
            action = self.validate_action(tank, actions.get(tank.id))
            self.move_tank(tank, action["move"])
            if action["fire"]:
                self.fire(tank, action["target"])
            tank.last_action = action["move"]
            tank.last_fire = action["fire"]
        self.move_bullets()
        self.collide_tanks()
        self.time_left = max(0.0, self.time_left - dt)
        self.frame_id += 1
        if self.time_left <= 0 or (len(self.tanks) > 1 and len(self.alive_tanks()) <= 1):
            self.finish("time" if self.time_left <= 0 else "elimination")
        snapshot = self.snapshot()
        self.snapshots.append(snapshot)
        return snapshot

    def finish(self, reason: str) -> None:
        if self.status == "ended":
            return
        self.status = "ended"
        candidates = self.alive_tanks() or self.tanks
        winner = max(candidates, key=lambda tank: (tank.kills, tank.hp, -tank.deaths)) if candidates else None
        self.match_result = {
            "reason": reason,
            "winner_id": winner.id if winner else None,
            "winner_name": winner.name if winner else None,
        }
        self.events.append({"type": "MATCH_END", **self.match_result})

    def replay(self) -> dict[str, Any]:
        return {
            "format": "tank-arena-replay-v1",
            "config": asdict(self.config),
            "names": list(self.names),
            "result": self.match_result,
            "snapshots": self.snapshots,
        }

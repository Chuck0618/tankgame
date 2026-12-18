"""Shared observation encoder: one pure-numpy implementation for dataset, trainer and client.

The encoder consumes a replay GAME_SNAPSHOT (or the equivalent viewer snapshot) plus a
focal tank id and rebuilds the same ego view the live server sends via STATE_UPDATE.

Information parity (v5): the NN trains on the SAME information every other client gets.
That means the full ``ghosts[]`` list (including hidden-phase coordinates, which the
hand-written strategies all read) and the per-enemy fields those strategies actually
use (kills, ammo, cooldown, last move, attack rate). No self-imposed handicaps.
"""
from __future__ import annotations

import numpy as np

MAP = (960.0, 600.0)
DIAG = np.hypot(*MAP).item()
MOVES = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY")
MOVE_INDEX = {name: index for index, name in enumerate(MOVES)}
WINDOW = 5  # stacked frames (0.25 s of history) for bullet/ghost tracking
DIRS = {
    "N": (0.0, -1.0), "NE": (0.7071, -0.7071), "E": (1.0, 0.0), "SE": (0.7071, 0.7071),
    "S": (0.0, 1.0), "SW": (-0.7071, 0.7071), "W": (-1.0, 0.0), "NW": (-0.7071, -0.7071),
    "STAY": (0.0, 0.0),
}

MAX_ENEMIES = 16   # 7 rivals + central fortress + up to 8 ghosts (all phases)
MAX_BULLETS = 40
MAX_WALLS = 12
ME_DIM = 19        # 14 base + kills + deaths + last-move(2) + attack_rate
ENEMY_DIM = 29     # 21 base + kills + deaths + ammo + cooldown + last-move(2) + attack_rate + connected
BULLET_DIM = 8
WALL_DIM = 5
OBS_DIM = ME_DIM + MAX_ENEMIES * ENEMY_DIM + MAX_BULLETS * BULLET_DIM + MAX_WALLS * WALL_DIM
PHASES = ("fade_in", "solid", "fade_out")  # hidden is encoded as all-zero phase bits


def _unit(direction: str) -> tuple[float, float]:
    return DIRS.get(direction, (0.0, 0.0))


def _capped(value: float, scale: float) -> float:
    return float(np.clip(value / scale, -1.0, 1.0))


def is_ghost(entity: dict) -> bool:
    return str(entity.get("id", "")).startswith("GHOST")


def is_center_fortress(entity: dict) -> bool:
    return entity.get("name") == "Central Fortress"


def fire_target(state: dict) -> str | None:
    """Default shot target: nearest shootable visible enemy, like the hand strategies do.

    The engine silently drops fire actions without a live target_id, so every NN
    client must attach one; ghosts are not shootable tanks and never qualify.
    """
    me = state["me"]
    best, best_distance = None, float("inf")
    for entity in state.get("enemies", []):
        if is_ghost(entity) or not entity.get("alive", True):
            continue
        distance = (entity["x"] - me["x"]) ** 2 + (entity["y"] - me["y"]) ** 2
        if distance < best_distance:
            best, best_distance = entity, distance
    return best["id"] if best else None


def _last_move(entity: dict) -> tuple[float, float]:
    """Unit vector of the entity's last movement; ghosts fall back to their velocity."""
    if "last_action" in entity:
        return _unit(entity.get("last_action", "STAY"))
    vx, vy = entity.get("vx", 0.0), entity.get("vy", 0.0)
    norm = float(np.hypot(vx, vy))
    return (vx / norm, vy / norm) if norm > 1e-6 else (0.0, 0.0)


def _me_vector(me: dict, time_left: float) -> list[float]:
    dx, dy = _unit(me.get("angle", "STAY"))
    lx, ly = _last_move(me)
    ammo = me.get("ammo")
    return [
        me["x"] / MAP[0], me["y"] / MAP[1],
        me["hp"] / max(1.0, me["max_hp"]),
        1.0 if me.get("cooldown_ready") else 0.0,
        1.0 if (ammo is None or me.get("ammo_infinite")) else ammo / 75.0,
        dx, dy,
        1.0 if me.get("wall_touching") else 0.0,
        min(1.0, me.get("idle_seconds", 0.0) / 3.0),
        _capped(me.get("knockback_x", 0.0), 60.0), _capped(me.get("knockback_y", 0.0), 60.0),
        1.0 if me.get("fortress") else 0.0,
        min(1.0, time_left / 90.0),
        1.0 if me.get("alive", True) else 0.0,
        min(1.0, me.get("kills", 0) / 8.0),
        min(1.0, me.get("deaths", 0) / 4.0),
        lx, ly,
        min(1.0, me.get("attack_rate", 0.0) / 2.0),
    ]


def _enemy_vector(entity: dict, me: dict) -> list[float]:
    dx, dy = _unit(entity.get("angle", "STAY"))
    lx, ly = _last_move(entity)
    phase = entity.get("phase")
    aim_x, aim_y = _unit(entity.get("aim_angle", "STAY")) if "aim_angle" in entity else (0.0, 0.0)
    ammo = entity.get("ammo")
    return [
        (entity["x"] - me["x"]) / MAP[0], (entity["y"] - me["y"]) / MAP[1],
        np.hypot(entity["x"] - me["x"], entity["y"] - me["y"]) / DIAG,
        (entity.get("hp") or 0.0) / max(1.0, entity.get("max_hp") or 1.0),
        dx, dy,
        1.0 if is_ghost(entity) else 0.0,
        1.0 if is_center_fortress(entity) else 0.0,
        0.0 if (is_ghost(entity) or is_center_fortress(entity)) else 1.0,
        1.0 if phase == "fade_in" else 0.0,
        1.0 if phase == "solid" else 0.0,
        1.0 if phase == "fade_out" else 0.0,
        min(1.0, entity.get("phase_left", 0.0) / 15.0),
        1.0 if entity.get("wall_touching") else 0.0,
        _capped(entity.get("knockback_x", 0.0), 60.0), _capped(entity.get("knockback_y", 0.0), 60.0),
        min(1.0, entity.get("idle_seconds", 0.0) / 3.0),
        1.0 if entity.get("alive", True) else 0.0,
        aim_x, aim_y,
        min(1.0, entity.get("kills", 0) / 8.0),
        min(1.0, entity.get("deaths", 0) / 4.0),
        1.0 if (ammo is None or entity.get("ammo_infinite")) else ammo / 75.0,
        1.0 if entity.get("cooldown_ready") else 0.0,
        lx, ly,
        min(1.0, entity.get("attack_rate", 0.0) / 2.0),
        1.0 if entity.get("connected", True) else 0.0,
        1.0,  # valid slot marker
    ]


def _bullet_vector(bullet: dict, me: dict, my_id: str) -> list[float]:
    return [
        (bullet["x"] - me["x"]) / MAP[0], (bullet["y"] - me["y"]) / MAP[1],
        np.hypot(bullet["x"] - me["x"], bullet["y"] - me["y"]) / DIAG,
        bullet["vx"] / 440.0, bullet["vy"] / 440.0,
        1.0 if bullet.get("owner_id") == my_id else 0.0,
        1.0 if bullet.get("ignore_walls") else 0.0,
        1.0,
    ]


def _wall_vector(wall: dict, me: dict) -> list[float]:
    cx = wall["x"] + wall["w"] / 2.0
    cy = wall["y"] + wall["h"] / 2.0
    return [
        (cx - me["x"]) / MAP[0], (cy - me["y"]) / MAP[1],
        wall["w"] / MAP[0], wall["h"] / MAP[1],
        1.0,
    ]


def visible_enemies(snapshot: dict, me: dict) -> list[dict]:
    """Full parity with the other clients: rival tanks plus ALL ghosts, hidden included."""
    enemies = [tank for tank in snapshot["tanks"]
               if tank.get("alive") and tank["id"] != me["id"]]
    enemies += list(snapshot.get("ghosts", []))
    return enemies


def _pad(rows: list[list[float]], cap: int, dim: int, sort_key=None) -> np.ndarray:
    if sort_key is not None:
        rows = sorted(rows, key=sort_key)[:cap]
    out = np.zeros((cap, dim), dtype=np.float32)
    for index, row in enumerate(rows[:cap]):
        out[index] = row
    return out


def encode_snapshot(snapshot: dict, tank_id: str) -> np.ndarray | None:
    """Flat float32 observation vector; None when the focal tank is absent."""
    me = next((tank for tank in snapshot["tanks"] if tank["id"] == tank_id), None)
    if me is None:
        return None
    parts = [np.asarray(_me_vector(me, snapshot.get("time_left", 0.0)), dtype=np.float32)]

    enemies = visible_enemies(snapshot, me)
    enemy_rows = [_enemy_vector(entity, me) for entity in enemies]
    parts.append(_pad(enemy_rows, MAX_ENEMIES, ENEMY_DIM,
                      sort_key=lambda row: row[2]).reshape(-1))  # nearest first so trimming keeps the closest

    bullets = snapshot.get("bullets", [])
    bullet_rows = [_bullet_vector(bullet, me, tank_id) for bullet in bullets]
    parts.append(_pad(bullet_rows, MAX_BULLETS, BULLET_DIM,
                      sort_key=lambda row: row[2]).reshape(-1))

    walls = snapshot.get("walls", [])
    wall_rows = [_wall_vector(wall, me) for wall in walls]
    parts.append(_pad(wall_rows, MAX_WALLS, WALL_DIM,
                      sort_key=lambda row: row[0] ** 2 + row[1] ** 2).reshape(-1))

    vector = np.concatenate(parts)
    assert vector.shape == (OBS_DIM,), (vector.shape, OBS_DIM)
    return vector


def encode_state(state: dict) -> np.ndarray:
    """Encode a live STATE_UPDATE (ego payload) with the same full information parity."""
    others = [entity for entity in state.get("enemies", []) if not is_ghost(entity)]
    snapshot = {"tanks": [state["me"]] + others, "ghosts": list(state.get("ghosts", [])),
                "bullets": state.get("bullets", []), "walls": state.get("walls", []),
                "time_left": state.get("time_left", 0.0)}
    return encode_snapshot(snapshot, state["me"]["id"])


class WindowBuffer:
    """Rolling stack of the newest WINDOW ego observations, zero-padded at match start.

    Mirrored exactly by the dataset loader: a new episode (frame_id <= previous or
    frame_id == 1) clears history, padded frames are all-zero on the left.
    """

    def __init__(self, window: int = WINDOW):
        self.window = max(1, window)
        self.frames: list[np.ndarray] = []
        self.last_frame = 0

    def push(self, state: dict) -> np.ndarray:
        frame_id = state.get("frame_id", 0)
        if frame_id == 1 or frame_id <= self.last_frame:
            self.frames = []
        self.last_frame = frame_id
        encoded = encode_state(state)
        self.frames.append(encoded)
        if len(self.frames) > self.window:
            self.frames.pop(0)
        pad = [np.zeros(OBS_DIM, dtype=np.float32)] * (self.window - len(self.frames))
        return np.concatenate(pad + self.frames)

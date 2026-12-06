"""Survival-first closest-approach dodging with automatic wall escape."""
import math


def _direction(dx, dy):
    if abs(dx) < 1 and abs(dy) < 1:
        return "STAY"
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def _dodge(state):
    me = state["me"]
    threats = []
    for bullet in state.get("bullets", []):
        if bullet.get("owner_id") == me.get("id"):
            continue
        vx, vy = bullet.get("vx", 0), bullet.get("vy", 0)
        speed2 = vx * vx + vy * vy
        if speed2 <= 0:
            continue
        t = ((me["x"] - bullet["x"]) * vx + (me["y"] - bullet["y"]) * vy) / speed2
        if not 0 <= t <= 1.0:
            continue
        cx, cy = bullet["x"] + vx * t, bullet["y"] + vy * t
        miss = math.hypot(me["x"] - cx, me["y"] - cy)
        if miss < 85:
            threats.append((miss, -vy, vx))
    if not threats:
        return None
    _miss, dx, dy = min(threats, key=lambda item: item[0])
    return _direction(dx, dy)


def decide(state):
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive")]
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}
    target = min(enemies, key=lambda e: e.get("distance", float("inf")))
    move = _dodge(state)
    if move is None and me.get("wall_touching"):
        move = _direction(state.get("map_width", 960) / 2 - me["x"],
                          state.get("map_height", 600) / 2 - me["y"])
    return {"move": move or "STAY", "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

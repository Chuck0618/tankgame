"""Conserve finite ammunition and disengage when only three rounds remain."""

def _direction(dx, dy):
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def decide(state):
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive") and not e.get("fortress")]
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}
    target = min(enemies, key=lambda e: e.get("distance", float("inf")))
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    ammo = me.get("ammo")
    low_ammo = ammo is not None and ammo <= 3
    move = _direction(-dx, -dy) if low_ammo else _direction(-dy, dx)
    worthwhile = target.get("distance", 9999) <= 430
    can_fire = bool(me.get("cooldown_ready")) and not low_ammo and worthwhile
    return {"move": move, "fire": can_fire, "target_id": target["id"]}

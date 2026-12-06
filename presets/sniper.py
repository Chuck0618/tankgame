"""Maintain a long firing lane; retreat from rushes and close on distant targets."""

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
    distance = target.get("distance", 0)
    if distance < 280:
        move = _direction(-dx, -dy)
    elif distance > 430:
        move = _direction(dx, dy)
    else:
        move = "STAY"
    return {"move": move, "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

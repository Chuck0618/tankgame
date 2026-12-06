"""Approach on a diagonal flank instead of driving straight at a target."""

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
    sign = 1 if (state.get("frame_id", 0) // 140) % 2 == 0 else -1
    # Mostly lateral motion with a small closing component.
    move = _direction(-dy * sign + dx * .22, dx * sign + dy * .22)
    return {"move": move, "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

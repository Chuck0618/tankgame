"""Wait for a close opportunity, then commit to an attack."""

def _toward(me, point):
    dx, dy = point["x"] - me["x"], point["y"] - me["y"]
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
    close = target.get("distance", 9999) < 380
    desperate = me.get("hp", 100) < 45 or state.get("time_left", 90) < 30
    move = _toward(me, target) if close or desperate else "STAY"
    return {"move": move, "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

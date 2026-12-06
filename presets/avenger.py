"""Hunt the current kill leader, falling back to the closest living player."""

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
    target = max(enemies, key=lambda e: (e.get("kills", 0), -e.get("distance", 9999)))
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    # Close directly once the kill leader is identified; stop at dueling range.
    move = "STAY" if target.get("distance", 9999) < 170 else _direction(dx, dy)
    return {"move": move, "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

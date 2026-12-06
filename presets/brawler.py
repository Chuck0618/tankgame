"""Focus the weakest player and stay at uncomfortably close range."""

def _toward(me, target):
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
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
    target = min(enemies, key=lambda e: (e.get("hp", 100), e.get("distance", 9999)))
    return {"move": _toward(me, target), "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

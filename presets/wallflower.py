"""Patrol a safe inner perimeter while firing across the arena."""

def _toward(me, point):
    dx, dy = point[0] - me["x"], point[1] - me["y"]
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def decide(state):
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive")]
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}
    target = min(enemies, key=lambda e: e.get("distance", float("inf")))
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    # Sixty-pixel clearance avoids the default wall-proximity damage band.
    route = [(60, 60), (width - 60, 60), (width - 60, height - 60), (60, height - 60)]
    waypoint = route[(state.get("frame_id", 0) // 90) % len(route)]
    return {"move": _toward(me, waypoint), "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

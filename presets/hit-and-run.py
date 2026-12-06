import math

def living_enemies(state):
    return [e for e in state.get("enemies", []) if e.get("alive")]

def nearest(state):
    enemies = living_enemies(state)
    return min(enemies, key=lambda e: e.get("distance", float("inf"))) if enemies else None

def toward(me, point):
    dx, dy = point["x"] - me["x"], point["y"] - me["y"]
    ns = "N" if dy < 0 else "S"
    ew = "E" if dx > 0 else "W"
    if abs(dx) > abs(dy) * 2.2:
        return ew
    if abs(dy) > abs(dx) * 2.2:
        return ns
    return ns + ew

def away(me, target):
    return toward(me, {"x": me["x"] - (target["x"] - me["x"]),
                       "y": me["y"] - (target["y"] - me["y"])})

def result(me, target, move):
    return {"move": move, "fire": bool(me.get("cooldown_ready")) and target is not None,
            "target_id": target["id"] if target else None}

def dodge(state):
    me = state["me"]
    for bullet in state.get("bullets", []):
        rx, ry = me["x"] - bullet["x"], me["y"] - bullet["y"]
        vx, vy = bullet["vx"], bullet["vy"]
        speed2 = vx * vx + vy * vy
        if speed2 <= 0:
            continue
        t = (rx * vx + ry * vy) / speed2
        if not 0 <= t <= 0.7:
            continue
        cx, cy = bullet["x"] + vx * t, bullet["y"] + vy * t
        if math.hypot(me["x"] - cx, me["y"] - cy) < 65:
            return toward(me, {"x": me["x"] - vy, "y": me["y"] + vx})
    return None

def decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    evasive = dodge(state)
    if evasive:
        return result(me, target, evasive)
    if target.get("distance", 9999) < 230:
        move = away(me, target)
    else:
        move = toward(me, target)
    return result(me, target, move)

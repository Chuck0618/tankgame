import math
"""Become more direct and aggressive as health disappears."""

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
    if me.get("hp", 100) <= 35:
        move = _direction(dx, dy)  # Injured: no hesitation and no retreat.
    else:
        # Healthy: a broad zigzag makes the initial approach less predictable.
        sign = 1 if (state.get("frame_id", 0) // 24) % 2 == 0 else -1
        move = _direction(dx - dy * .65 * sign, dy + dx * .65 * sign)
    if not clear_shot(state, target):
        point = reposition_point(state, target)
        return {"move": _direction(point["x"] - me["x"], point["y"] - me["y"]),
                "fire": False, "target_id": target["id"]}
    return {"move": move, "fire": bool(me.get("cooldown_ready")),
            "target_id": target["id"]}

# Ballistic occlusion is not wall-damage avoidance. Offensive tanks may still
# touch walls; they only relocate when a wall makes the current shot impossible.
def segment_clear(start, target, walls, padding=3):
    x1, y1 = start["x"], start["y"]
    dx, dy = target["x"] - x1, target["y"] - y1
    for wall in walls:
        wx, wy = wall["x"] - padding, wall["y"] - padding
        ww, hh = wall["w"] + 2 * padding, wall["h"] + 2 * padding
        lower, upper = 0.0, 1.0
        valid = True
        for p, q in [(-dx, x1 - wx), (dx, wx + ww - x1),
                     (-dy, y1 - wy), (dy, wy + hh - y1)]:
            if abs(p) < 1e-12:
                if q < 0:
                    valid = False; break
                continue
            ratio = q / p
            if p < 0:
                if ratio > upper: valid = False; break
                lower = max(lower, ratio)
            else:
                if ratio < lower: valid = False; break
                upper = min(upper, ratio)
        if valid and lower <= upper:
            return False
    return True


def clear_shot(state, target):
    me = state["me"]
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    distance = math.hypot(dx, dy)
    if distance < 1:
        return False
    muzzle = {"x": me["x"] + dx / distance * 22,
              "y": me["y"] + dy / distance * 22}
    return segment_clear(muzzle, target, state.get("walls", []))


def reposition_point(state, target):
    me = state["me"]
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    distance = math.hypot(dx, dy)
    if distance < 1:
        return dict(me)
    forward_x, forward_y = dx / distance, dy / distance
    preferred = 1 if (state.get("frame_id", 0) // 120) % 2 == 0 else -1
    walls = state.get("walls", [])
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    best = None
    best_score = None
    for sign in (preferred, -preferred):
        point = {"x": me["x"] - forward_y * 90 * sign + forward_x * 24,
                 "y": me["y"] + forward_x * 90 * sign + forward_y * 24}
        if not 36 <= point["x"] <= width - 36 or not 36 <= point["y"] <= height - 36:
            continue
        reachable = segment_clear(me, point, walls, padding=18)
        future_clear = segment_clear(point, target, walls)
        score = (int(reachable), int(future_clear), -math.hypot(target["x"] - point["x"], target["y"] - point["y"]))
        if best_score is None or score > best_score:
            best, best_score = point, score
    if best is not None:
        return best
    return {"x": min(max(me["x"] - forward_y * 90 * preferred, 36), width - 36),
            "y": min(max(me["y"] + forward_x * 90 * preferred, 36), height - 36)}

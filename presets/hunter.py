import math

def living_enemies(state):
    return [e for e in state.get("enemies", []) if e.get("alive") and not e.get("fortress")]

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

def _combat_decide(state):
    me = state.get("me", {})
    target = nearest(state)
    if not me.get("alive") or target is None:
        return {"move": "STAY", "fire": False, "target_id": None}
    if not clear_shot(state, target):
        point = reposition_point(state, target)
        return {"move": toward(me, point), "fire": False, "target_id": target["id"]}
    return result(me, target, toward(me, target))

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

# Every default player dodges fortress rounds, including offensive archetypes.
# Only movement is overridden; a legal shot at an ordinary player may continue.
def fortress_direction(dx, dy):
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def fortress_dodge(state):
    me = state.get("me", {})
    if not me.get("alive"):
        return None
    best = None
    for bullet in state.get("bullets", []):
        if bullet.get("owner_id") != "FORT":
            continue
        vx, vy = bullet.get("vx", 0), bullet.get("vy", 0)
        speed2 = vx * vx + vy * vy
        if speed2 <= 0:
            continue
        rx, ry = me["x"] - bullet["x"], me["y"] - bullet["y"]
        t = (rx * vx + ry * vy) / speed2
        if not 0 <= t <= .9:
            continue
        cx, cy = bullet["x"] + vx * t, bullet["y"] + vy * t
        miss = math.hypot(me["x"] - cx, me["y"] - cy)
        if miss < 80 and (best is None or t < best[0]):
            best = (t, -vy, vx)
    if best is None:
        return None
    return fortress_direction(best[1], best[2])


# Avoid the fortress body as a lethal 40px collision obstacle. This is separate
# from target selection and from closest-approach bullet evasion.
def fortress_body_avoidance(state):
    me = state.get("me", {})
    if not me.get("alive"):
        return None
    fortress = None
    for enemy in state.get("enemies", []):
        if enemy.get("alive") and enemy.get("fortress"):
            distance = math.hypot(me["x"] - enemy["x"], me["y"] - enemy["y"])
            if distance < 95 and (fortress is None or distance < fortress[0]):
                fortress = (distance, enemy)
    if fortress is None:
        return None
    distance, fort = fortress
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    best_move, best_distance = None, distance
    for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0),
                   (1, 0), (-1, 1), (0, 1), (1, 1)]:
        scale = math.sqrt(.5) if dx and dy else 1
        point = {"x": me["x"] + dx * scale * 70, "y": me["y"] + dy * scale * 70}
        if not 25 <= point["x"] <= width - 25 or not 25 <= point["y"] <= height - 25:
            continue
        blocked = any(wall["x"] - 18 < point["x"] < wall["x"] + wall["w"] + 18 and
                      wall["y"] - 18 < point["y"] < wall["y"] + wall["h"] + 18
                      for wall in state.get("walls", []))
        if blocked:
            continue
        future = math.hypot(point["x"] - fort["x"], point["y"] - fort["y"])
        if future > best_distance:
            best_move, best_distance = (dx, dy), future
    if best_move is not None:
        return fortress_direction(*best_move)
    dx, dy = me["x"] - fort["x"], me["y"] - fort["y"]
    if abs(dx) + abs(dy) < 1e-9:
        dx = 1 if state.get("frame_id", 0) % 2 == 0 else -1
        dy = 1 if state.get("frame_id", 0) % 3 == 0 else -1
    return fortress_direction(dx, dy)


def decide(state):
    action = _combat_decide(state)
    dodge = fortress_body_avoidance(state) or fortress_dodge(state)
    if dodge:
        action = dict(action)
        action["move"] = dodge
    return action

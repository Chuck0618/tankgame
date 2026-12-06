"""Conservative ammo budgeting: preserve useful shots for the late match."""
import math


def _direction(dx, dy):
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return "STAY"
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def _toward(me, point):
    return _direction(point["x"] - me["x"], point["y"] - me["y"])


def _segment_clear(start, target, walls, padding=3):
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


def _clear_shot(state, target):
    me = state["me"]
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    distance = math.hypot(dx, dy)
    if distance < 1:
        return False
    muzzle = {"x": me["x"] + dx / distance * 22,
              "y": me["y"] + dy / distance * 22}
    return _segment_clear(muzzle, target, state.get("walls", []))


def _wall_escape(state):
    me = state["me"]
    if not me.get("wall_touching"):
        return None
    rx = ry = 0.0
    for wall in state.get("walls", []):
        cx = min(max(me["x"], wall["x"]), wall["x"] + wall["w"])
        cy = min(max(me["y"], wall["y"]), wall["y"] + wall["h"])
        dx, dy = me["x"] - cx, me["y"] - cy
        distance = math.hypot(dx, dy)
        if distance > 1e-9:
            rx += 3 * dx / distance; ry += 3 * dy / distance
    if abs(rx) + abs(ry) < 1e-9:
        rx = state.get("map_width", 960) / 2 - me["x"]
        ry = state.get("map_height", 600) / 2 - me["y"]
    return _direction(rx, ry)


def _reposition(state, target):
    me = state["me"]
    dx, dy = target["x"] - me["x"], target["y"] - me["y"]
    distance = max(1, math.hypot(dx, dy))
    preferred = 1 if (state.get("frame_id", 0) // 100) % 2 == 0 else -1
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    best, best_score = None, None
    for sign in (preferred, -preferred):
        point = {"x": me["x"] - dy / distance * 80 * sign + dx / distance * 20,
                 "y": me["y"] + dx / distance * 80 * sign + dy / distance * 20}
        if not 35 <= point["x"] <= width - 35 or not 35 <= point["y"] <= height - 35:
            continue
        score = (int(_segment_clear(me, point, state.get("walls", []), 18)),
                 int(_segment_clear(point, target, state.get("walls", []))))
        if best_score is None or score > best_score:
            best, best_score = point, score
    return best or target


def _fire_interval(state):
    me = state["me"]
    ammo = me.get("ammo")
    if me.get("ammo_infinite") or ammo is None:
        return 1
    if ammo <= 0:
        return None
    time_left = max(0.0, state.get("time_left", 90))
    if time_left <= 8:
        return 1  # Reserved rounds become useful instead of expiring unused.
    # Approximate 20 TPS; the ratio continually adapts after every actual shot.
    return max(2, math.ceil(20 * time_left / ammo))


def _combat_decide(state):
    me = state.get("me", {})
    enemies = [e for e in state.get("enemies", []) if e.get("alive") and not e.get("fortress")]
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}
    target = min(enemies, key=lambda e: e.get("distance", float("inf")))
    distance = target.get("distance", 9999)
    clear = _clear_shot(state, target)
    interval = _fire_interval(state)
    late = state.get("time_left", 90) <= 20
    useful_range = 460 if late else 360
    scheduled = interval is not None and state.get("frame_id", 0) % interval == 0
    fire = bool(me.get("cooldown_ready")) and clear and scheduled and distance <= useful_range

    if not clear:
        move = _toward(me, _reposition(state, target))
    elif distance < 180:
        move = _direction(me["x"] - target["x"], me["y"] - target["y"])
    elif distance > useful_range:
        move = _toward(me, target)
    else:
        move = _direction(-(target["y"] - me["y"]), target["x"] - me["x"])
    move = _wall_escape(state) or move
    return {"move": move, "fire": fire, "target_id": target["id"]}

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

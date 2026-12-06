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
    evasive = wall_escape(state) or dodge(state)
    if evasive:
        return result(me, target, evasive)
    if target.get("distance", 9999) < 230:
        move = away(me, target)
    else:
        move = toward(me, target)
    return result(me, target, move)


# Move normally until the engine activates the actual wall-damage warning.
# Only then override this preset's ordinary movement and leave the danger band.
def wall_direction(dx, dy):
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return "STAY"
    if abs(dx) > 2.2 * abs(dy):
        return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx):
        return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")


def wall_escape(state):
    me = state.get("me", {})
    if not me.get("alive"):
        return None
    x, y = me.get("x", 0), me.get("y", 0)
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    margin = 72.0
    warning = bool(me.get("wall_touching"))
    if not warning:
        return None
    rx = ry = 0.0
    # Repulsion from the four damage-active map boundaries.
    if x < margin: rx += (margin - x) / margin
    if x > width - margin: rx -= (x - (width - margin)) / margin
    if y < margin: ry += (margin - y) / margin
    if y > height - margin: ry -= (y - (height - margin)) / margin
    for wall in state.get("walls", []):
        wx, wy, ww, wh = wall["x"], wall["y"], wall["w"], wall["h"]
        cx = min(max(x, wx), wx + ww)
        cy = min(max(y, wy), wy + wh)
        dx, dy = x - cx, y - cy
        distance = math.hypot(dx, dy)
        if distance >= margin:
            continue
        if distance > 1e-9:
            weight = (margin - distance) / margin
            rx += dx / distance * weight
            ry += dy / distance * weight
        else:
            # Defensive fallback for a center exactly level with a rectangle.
            exits = [(abs(x - wx), -1.0, 0.0), (abs(wx + ww - x), 1.0, 0.0),
                     (abs(y - wy), 0.0, -1.0), (abs(wy + wh - y), 0.0, 1.0)]
            _distance, dx, dy = min(exits, key=lambda item: item[0])
            rx += 2 * dx; ry += 2 * dy
    if warning and abs(rx) + abs(ry) < 1e-9:
        rx, ry = width / 2 - x, height / 2 - y
    direction = wall_direction(rx, ry)
    return None if direction == "STAY" else direction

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

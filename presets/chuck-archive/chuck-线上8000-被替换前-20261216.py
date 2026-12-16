import math

# ---------- 基础工具 ----------
def living_enemies(state):
    return [e for e in state.get("enemies", []) if e.get("alive") and not e.get("fortress")]

def direction_between(src, dst):
    dx, dy = dst["x"] - src["x"], dst["y"] - src["y"]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6: return "STAY"
    if abs(dx) > 2.2 * abs(dy): return "E" if dx > 0 else "W"
    if abs(dy) > 2.2 * abs(dx): return "S" if dy > 0 else "N"
    return ("S" if dy > 0 else "N") + ("E" if dx > 0 else "W")

def direction_away(src, threat):
    dx, dy = src["x"] - threat["x"], src["y"] - threat["y"]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6: return "S"
    return direction_between(src, {"x": src["x"] + dx, "y": src["y"] + dy})

def direction_tangent(src, target, frame_id):
    dx, dy = target["x"] - src["x"], target["y"] - src["y"]
    sign = 1 if (frame_id // 30) % 2 == 0 else -1
    return direction_between(src, {"x": src["x"] - dy * sign, "y": src["y"] + dx * sign})

def segment_clear(start, target, walls, padding=3.0):
    x1, y1 = start["x"], start["y"]
    dx, dy = target["x"] - x1, target["y"] - y1
    for wall in walls:
        wx, wy, ww, wh = wall["x"] - padding, wall["y"] - padding, wall["w"] + 2*padding, wall["h"] + 2*padding
        lower, upper = 0.0, 1.0
        valid = True
        for p, q in [(-dx, x1-wx), (dx, wx+ww-x1), (-dy, y1-wy), (dy, wy+wh-y1)]:
            if abs(p) < 1e-12:
                if q < 0: valid = False; break
                continue
            ratio = q / p
            if p < 0:
                if ratio > upper: valid = False; break
                lower = max(lower, ratio)
            else:
                if ratio < lower: valid = False; break
                upper = min(upper, ratio)
        if valid and lower <= upper: return False
    return True

def clear_shot(state, target):
    me = state["me"]
    dist = math.hypot(target["x"] - me["x"], target["y"] - me["y"])
    if dist < 1: return False
    muzzle = {"x": me["x"] + (target["x"]-me["x"])/dist*22, "y": me["y"] + (target["y"]-me["y"])/dist*22}
    return segment_clear(muzzle, target, state.get("walls", []))

# ---------- 优先级 1：碰撞规避（最高）----------
def collision_escape(state):
    me = state["me"]
    # 堡垒碰撞范围 40px，但留出安全余量到 70px
    for e in state.get("enemies", []):
        if not e.get("alive"): continue
        dist = math.hypot(me["x"]-e["x"], me["y"]-e["y"])
        danger = 70 if e.get("fortress") else 60 # 普通坦克 60px 外就安全
        if dist < danger:
            return direction_away(me, e)
    return None

# ---------- 优先级 2：子弹躲避（堡垒弹优先）----------
def dodge_bullet(state):
    me = state["me"]
    best_move, best_urgency = None, -1.0
    for b in state.get("bullets", []):
        rx, ry = me["x"]-b["x"], me["y"]-b["y"]
        vx, vy = b["vx"], b["vy"]
        speed2 = vx*vx + vy*vy
        if speed2 <= 0: continue
        t = (rx*vx + ry*vy) / speed2
        if not (0 <= t <= 0.75): continue
        cx, cy = b["x"]+vx*t, b["y"]+vy*t
        closest = math.hypot(me["x"]-cx, me["y"]-cy)
        threat_range = 90 if b.get("ignore_walls") else 55
        if closest < threat_range:
            urgency = (threat_range - closest) / threat_range * (1.5 if b.get("ignore_walls") else 1.0)
            perp = {"x": me["x"] - vy, "y": me["y"] + vx}
            candidate = direction_between(me, perp)
            if candidate == "STAY": candidate = "S"
            if urgency > best_urgency:
                best_urgency, best_move = urgency, candidate
    return best_move

# ---------- 优先级 3：墙体伤害规避（仅在 wall_touching 时触发）----------
def wall_escape(state):
    me = state.get("me", {})
    if not me.get("alive") or not me.get("wall_touching"): return None
    x, y = me.get("x", 0), me.get("y", 0)
    margin = 45.0 # 只需微调即可脱离 2px 危险带
    rx = ry = 0.0
    # 边界斥力
    if x < margin: rx += (margin-x)/margin
    if x > state.get("map_width",960)-margin: rx -= (x-(state.get("map_width",960)-margin))/margin
    if y < margin: ry += (margin-y)/margin
    if y > state.get("map_height",600)-margin: ry -= (y-(state.get("map_height",600)-margin))/margin
    # 墙体斥力
    for wall in state.get("walls", []):
        cx, cy = max(wall["x"], min(x, wall["x"]+wall["w"])), max(wall["y"], min(y, wall["y"]+wall["h"]))
        dx, dy = x-cx, y-cy
        d = math.hypot(dx, dy)
        if d < 1e-6: rx += 1.0; ry += 1.0
        elif d < margin:
            force = (margin-d)/margin
            rx += dx/d*force; ry += dy/d*force
    if abs(rx) < 1e-6 and abs(ry) < 1e-6: return "STAY"
    return direction_between({"x":0,"y":0}, {"x":rx,"y":ry})

# ---------- 主决策 ----------
def decide(state):
    me = state.get("me", {})
    enemies = living_enemies(state)
    if not me.get("alive") or not enemies:
        return {"move": "STAY", "fire": False, "target_id": None}

    # P1: 碰撞规避（碰到就死，最高优先级）
    move = collision_escape(state)
    if move:
        return {"move": move, "fire": False, "target_id": None}

    # P2: 躲子弹（堡垒穿墙弹威胁半径更大）
    move = dodge_bullet(state)
    if move:
        target = min(enemies, key=lambda e: e.get("distance", 1e9))
        return {"move": move, "fire": bool(me.get("cooldown_ready")), "target_id": target["id"]}

    # P3: 墙体伤害规避（只有 wall_touching 为真时才动）
    move = wall_escape(state)
    if move:
        target = min(enemies, key=lambda e: e.get("distance", 1e9))
        return {"move": move, "fire": bool(me.get("cooldown_ready")), "target_id": target["id"]}

    # P4: 目标选择（低血量优先 + 无遮挡 + 距离近）
    def score(e):
        hp_s = (1 - e.get("hp",100)/max(e.get("max_hp",100),1)) * 60
        dist = e.get("distance", 500)
        dist_s = max(0, (500-dist)/500) * 30
        shot_s = 20 if clear_shot(state, e) else 0
        return hp_s + dist_s + shot_s
    target = max(enemies, key=score)
    dist = target.get("distance", math.hypot(target["x"]-me["x"], target["y"]-me["y"]))

    # P5: 走位（中距离切线环绕，避免站桩和直线冲锋）
    if dist < 170: move = direction_away(me, target)
    elif dist > 430: move = direction_between(me, target)
    else: move = direction_tangent(me, target, state.get("frame_id", 0))

    # P6: 开火（视线清晰 + 弹药管理）
    can_fire = bool(me.get("cooldown_ready"))
    ammo = me.get("ammo")
    infinite = me.get("ammo_infinite", False) or ammo is None
    if can_fire and not infinite:
        if ammo <= 3: can_fire = False          # 留底弹自卫
        elif ammo <= 8 and not clear_shot(state, target): can_fire = False # 弹药少不打遮挡枪
    if dist > 520 or (can_fire and not clear_shot(state, target)):
        can_fire = False

    return {"move": move, "fire": can_fire, "target_id": target["id"]}
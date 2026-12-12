# -*- coding: utf-8 -*-
"""King — 积分制坦克策略（对应 tankgame 最新版引擎规则）

核心思路：名次按 存活 > 击杀 > 血量 > 死亡少 排序，第 1/2/3 名拿 4/2/1 分。
所以目标是：① 绝不白死（不撞车、不贴墙、躲子弹）② 只打有把握的枪，收割残血
③ 保持中远距离，让别的坦克互相消耗，最后靠存活+击杀数拿第一。

引擎要点（arena/engine.cpp）：
- 车半径为 15 的方块（半宽 15）；两车中心距 < 30 时双方各扣 200 血 → 100 血必然同归于尽
- 贴墙判定：距墙/边界 ≤ 15 + wall_damage_range(2)；每秒扣 5 血
- 子弹速度 340，每 tick(0.05s) 走 17px；命中判定为半宽 18 的方块；伤害 25；冷却 0.55s
- 枪口指向“当前”目标位置，没有提前量 → 横向移动就能躲弹
- 默认弹药 30 发、有限 → 每发都要值
- 堡垒不参与排名；它的子弹穿墙、三发扇形，一律躲开且不打它
"""

import math

DIRS = {
    "N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0),
    "NE": (0.7071, -0.7071), "NW": (-0.7071, -0.7071),
    "SE": (0.7071, 0.7071), "SW": (-0.7071, 0.7071), "STAY": (0, 0),
}
ORDER = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]

STEP = 125 * 0.05                 # 每 tick 位移 6.25
DIAG = STEP * 0.7071
BODY = 15                         # 车体半宽
WALL_ZONE = BODY + 2 + 3          # 18：开始扣血/贴墙区，留 3px 余量
WALL_AVOID = 46                   # 墙边软规避半径
WALL_RISK = 12                    # 不贴墙时，下一帧进入 WALL_ZONE 的格子的额外代价
COLLIDE = 30 + 4                  # 34：与其他车体保持的最小中心距（含余量）
FORT_GAP = 40 + 6                 # 堡垒碰撞距离 40
HITBOX = 18
MUZZLE = 22
BULLET_SPEED = 340.0
DT = 0.05
FLIGHT = 0.9                      # 预判子弹飞行时间上限
FINISH = 12.0                     # 残局秒数


# ---------- 基础几何 ----------

def _seg_rect(px, py, qx, qy, rx, ry, rw, rh, pad):
    """线段 pq 是否与膨胀 pad 的矩形相交"""
    minx, maxx = rx - pad, rx + pad + rw
    miny, maxy = ry - pad, ry + pad + rh
    dx, dy = qx - px, qy - py
    t0, t1 = 0.0, 1.0
    for p, q, lo, hi in ((px, dx, minx, maxx), (py, dy, miny, maxy)):
        if abs(q) < 1e-9:
            if p < lo or p > hi:
                return False
        else:
            a, b = (lo - p) / q, (hi - p) / q
            if a > b:
                a, b = b, a
            t0, t1 = max(t0, a), min(t1, b)
            if t0 > t1:
                return False
    return True


def _rect_dist(px, py, rx, ry, rw, rh):
    cx = min(max(px, rx), rx + rw)
    cy = min(max(py, ry), ry + rh)
    return math.hypot(px - cx, py - cy)


def _clear(state, x, y, tx, ty, foe_wall_touching):
    """射击视线：目标贴墙时忽略该墙（引擎子弹可贴边命中）"""
    for w in state.get("walls") or []:
        wx, wy, ww, wh = w["x"], w["y"], w["width"], w["height"]
        if foe_wall_touching and _rect_dist(tx, ty, wx, wy, ww, wh) <= BODY + 4:
            continue
        if _seg_rect(x, y, tx, ty, wx, wy, ww, wh, 3):
            return False
    return True


def _inside(state, x, y):
    return BODY + 1 <= x <= state["map_width"] - BODY - 1 and \
        BODY + 1 <= y <= state["map_height"] - BODY - 1


def _blocked(state, x, y, extra=()):
    if not _inside(state, x, y):
        return True
    for w in state.get("walls") or []:
        if abs(x - w["x"]) <= w["width"] / 2 and abs(y - w["y"]) <= w["height"] / 2:
            return True
    for (ox, oy, r) in extra:
        if abs(x - ox) < r and abs(y - oy) < r:
            return True
    return False


def _wall_penalty(state, x, y):
    """到墙/边界的距离越小代价越大"""
    worst = 0.0
    for w in state.get("walls") or []:
        d = _rect_dist(x, y, w["x"], w["y"], w["width"], w["height"])
        if d < WALL_AVOID:
            worst = max(worst, WALL_AVOID - d)
    d = min(x, y, state["map_width"] - x, state["map_height"] - y)
    if d < WALL_AVOID:
        worst = max(worst, WALL_AVOID - d)
    return worst


def _next_pos(state, x, y, move):
    dx, dy = DIRS[move]
    s = STEP if (dx and dy) else STEP if (dx or dy) else 0
    if dx and dy:
        s = DIAG
    tx, ty = x + dx * s, y + dy * s
    if _blocked(state, tx, ty):
        if dx and not _blocked(state, x + dx * STEP, y):
            tx, ty = x + dx * STEP, y
        elif dy and not _blocked(state, x, y + dy * STEP):
            tx, ty = x, y + dy * STEP
        else:
            tx, ty = x, y
    return tx, ty


def _wall_risk(state, x, y, move):
    """该走法是否会在下一帧进入贴墙扣血区"""
    nx, ny = _next_pos(state, x, y, move)
    return _wall_penalty(state, nx, ny) >= WALL_AVOID - WALL_ZONE - 1


# ---------- 威胁 ----------

def _bullet_threats(state):
    """返回 (x, y, vx, vy, r, ignore_walls)"""
    out = []
    speed = state.get("bullet_speed") or BULLET_SPEED
    for b in state.get("bullets") or []:
        fx = b.get("vx")
        fy = b.get("vy")
        if fx is None:
            ang = math.radians(b.get("angle", 0))
            fx, fy = math.cos(ang) * speed, math.sin(ang) * speed
        owner = b.get("owner_id", b.get("owner"))
        fort = owner == "FORT" or b.get("ignore_walls")
        out.append((b["x"], b["y"], fx, fy, 27 if fort else HITBOX, bool(fort)))
    return out


def _bullet_danger(state, x, y, fort_danger):
    best = 0.0
    for (bx, by, vx, vy, r, fort) in _bullet_threats(state):
        if not fort and fort_danger:      # 堡垒弹优先躲，普通弹与堡垒弹同权时不特殊处理
            pass
        vx_, vy_ = vx * DT, vy * DT
        # 最近距离：逐子步近似（4px 子步 → 每步 dt/4）
        t = 0.0
        dmin = 1e9
        while t < FLIGHT:
            px, py = bx + vx_ * (t / DT), by + vy_ * (t / DT)
            dmin = min(dmin, abs(px - x) + abs(py - y))
            if dmin > 160:
                break
            t += DT
        if dmin < r + BODY + 14:
            best = max(best, 1.0 if fort else 0.9)
    return best


# ---------- 辅助 ----------

def _living_enemies(state):
    me = state["me"]
    return [e for e in state.get("enemies") or []
            if e.get("alive", True) and not e.get("fortress") and e["id"] != me["id"]]


def _fortress(state):
    for e in state.get("enemies") or []:
        if e.get("fortress"):
            return e
    return None


def _pick_target(state, foes, my_kills):
    """选值得打的靶子：残血 > 正在挨打 > 领先者 > 近距离"""
    best = None
    best_score = -1e9
    for e in foes:
        d = e.get("distance") or math.hypot(e["x"] - state["me"]["x"], e["y"] - state["me"]["y"])
        sc = -d * 0.6
        hp = e.get("hp", 100)
        if hp <= 25:
            sc += 420 + (25 - hp) * 6       # 一枪带走
        elif hp <= 50:
            sc += 120
        sc -= e.get("deaths", 0) * 60       # 死过的人再死不涨名次，少打
        sc += e.get("kills", 0) * 50
        if e.get("kills", 0) > my_kills:
            sc += 80
        if d < 170:
            sc += (170 - d) * 0.8
        if sc > best_score:
            best_score, best = sc, e
    return best


def _approach(state, tgt, d, n_alive):
    """走位：保持能打到的距离，绕着目标转"""
    me = state["me"]
    if d > 300:
        want = 250
    elif d < 110:
        want = 175
    else:
        want = 200 if n_alive >= 5 else 170
    ax, ay = tgt["x"] - me["x"], tgt["y"] - me["y"]
    if d < 1e-6:
        return "STAY"
    ux, uy = ax / d, ay / d
    radial = 1.0 if d > want + 15 else (-1.0 if d < want - 15 else 0.0)
    side = math.cos(me["x"] * 0.013 + me["y"] * 0.017)  # 稳定选边，避免抖动
    bx, by = -uy * side, ux * side
    drift = 0.8 if d < 260 else 0.3           # 横向漂移：让对手的预瞄打空
    vx, vy = ux * radial + bx * (0.9 if radial >= 0 else 1.2) + bx * drift, \
        uy * radial + by * (0.9 if radial >= 0 else 1.2) + by * drift
    # 朝场地中心偏移，避免被逼到角落
    cx, cy = state["map_width"] / 2 - me["x"], state["map_height"] / 2 - me["y"]
    cl = math.hypot(cx, cy) or 1
    if cl > 220:
        vx += cx / cl * 0.6
        vy += cy / cl * 0.6
    best, best_sc = "STAY", -1e9
    for m in ORDER:
        dx, dy = DIRS[m]
        sc = dx * vx + dy * vy
        if m == "STAY":
            sc -= 0.15
        if sc > best_sc:
            best_sc, best = sc, m
    return best


# ---------- 主决策 ----------

def decide(state):
    try:
        return _decide(state)
    except Exception:
        return {"move": "STAY", "fire": False, "target_id": None}


def _decide(state):
    me = state["me"]
    x, y = me["x"], me["y"]
    foes = _living_enemies(state)
    fort = _fortress(state)
    n_alive = len(foes) + 1
    time_left = state.get("time_left", 90)
    finishing = time_left <= FINISH
    # 没子弹就别开枪（服务端也会拒）
    ammo = me.get("ammo")
    no_ammo = (ammo is not None and ammo <= 0)
    cd_ready = me.get("cooldown_ready", True)

    # 1) 躲子弹（含堡垒弹）：只覆盖移动，保留开火
    fort_danger = False
    if fort and fort.get("alive", True):
        fa = fort.get("aim_angle")
        if fort.get("turret_aligned") and fa is not None:
            ax, ay = math.cos(fa), math.sin(fa)
            px, py = x - fort["x"], y - fort["y"]
            proj = px * ax + py * ay
            perp = abs(px * -ay + py * ax)
            if 0 < proj < 900 and perp < 40:
                fort_danger = True
    danger = _bullet_danger(state, x, y, fort_danger)
    if danger >= 0.9 or fort_danger:
        best, best_sc = "STAY", -1e9
        for m in ORDER:
            nx, ny = _next_pos(state, x, y, m)
            if m != "STAY" and _wall_penalty(state, nx, ny) >= WALL_AVOID - WALL_ZONE:
                continue
            sc = -_bullet_danger(state, nx, ny, fort_danger) * 100 - \
                _wall_penalty(state, nx, ny) * 0.8
            if m == "STAY":
                sc -= 4
            if sc > best_sc:
                best_sc, best = sc, m
        move = best
        tgt = _pick_target(state, foes, me.get("kills", 0)) if foes else None
        if tgt is not None and cd_ready and not no_ammo:
            d = tgt.get("distance", 0)
            if _clear(state, x, y, tgt["x"], tgt["y"], tgt.get("wall_touching", False)) and \
                    (tgt.get("hp", 100) <= 25 or d < 120):
                return {"move": move, "fire": True, "target_id": tgt["id"]}
        return {"move": move, "fire": False, "target_id": None}

    # 2) 贴墙脱困：wall_touching 或 即将进入扣血区
    near_wall = _wall_penalty(state, x, y) >= WALL_AVOID - WALL_ZONE
    if me.get("wall_touching") or near_wall:
        best, best_sc = "STAY", -1e9
        for m in ORDER:
            if m == "STAY":
                continue
            nx, ny = _next_pos(state, x, y, m)
            if not _inside(state, nx, ny):
                continue
            sc = -_wall_penalty(state, nx, ny) - _bullet_danger(state, nx, ny, False) * 30
            if sc > best_sc:
                best_sc, best = sc, m
        return {"move": best, "fire": False, "target_id": None}

    # 3) 不撞车：双车碰撞双方各扣 200，100 血必死
    blockers = []
    for e in foes + ([fort] if fort else []):
        if not e.get("alive", True):
            continue
        d = e.get("distance") or math.hypot(e["x"] - x, e["y"] - y)
        r = (FORT_GAP if e.get("fortress") else COLLIDE)
        if d < r + 45:
            blockers.append((e["x"], e["y"], r))
    move = None
    if blockers:
        best, best_sc = None, -1e9
        for m in ORDER:
            if m == "STAY":
                continue
            nx, ny = _next_pos(state, x, y, m)
            if not _inside(state, nx, ny):
                continue
            sc = 0.0
            for (ox, oy, r) in blockers:
                d = math.hypot(nx - ox, ny - oy)
                if d < r:
                    sc -= 400 + (r - d)
                else:
                    sc += min(d - r, 40)
            sc -= _wall_penalty(state, nx, ny) * 1.2
            sc -= _bullet_danger(state, nx, ny, False) * 50
            if sc > best_sc:
                best_sc, best = sc, m
        move = best

    # 4) 选目标与开火
    tgt = _pick_target(state, foes, me.get("kills", 0)) if foes else None
    fire = False
    target_id = None
    if tgt is not None and cd_ready and not no_ammo:
        d = tgt.get("distance", 0)
        hp = tgt.get("hp", 100)
        # 弹药策略：残血一枪带走永远打；否则有限弹药只在中近距离打
        if ammo is not None and not me.get("ammo_infinite") and hp > 25:
            if ammo <= 8 and d > 170:
                d_max = 0
            elif ammo <= 8:
                d_max = 170
            elif finishing:
                d_max = 330
            else:
                d_max = 300
        else:
            d_max = 360 if finishing else 330
        if d <= d_max and _clear(state, x, y, tgt["x"], tgt["y"], tgt.get("wall_touching", False)):
            fire, target_id = True, tgt["id"]

    # 5) 走位
    if move is None:
        if tgt is None:
            # 没人可打：回中心保命
            cx, cy = state["map_width"] / 2 - x, state["map_height"] / 2 - y
            best, best_sc = "STAY", -1e9
            for m in ORDER:
                dx, dy = DIRS[m]
                sc = dx * cx + dy * cy
                if sc > best_sc:
                    best_sc, best = sc, m
            move = best
        else:
            move = _approach(state, tgt, tgt.get("distance", 0), n_alive)
        # 软规避：下一步会贴墙就改方向
        if move != "STAY" and _wall_risk(state, x, y, move):
            alts = [m for m in ORDER
                    if m != "STAY" and not _wall_risk(state, x, y, m)
                    and _inside(state, *_next_pos(state, x, y, m))]
            if alts:
                vx, vy = DIRS[move]
                move = max(alts, key=lambda m: DIRS[m][0] * vx + DIRS[m][1] * vy)
            else:
                move = "STAY" if _wall_penalty(state, x, y) < WALL_AVOID - WALL_ZONE else "STAY"

    return {"move": move, "fire": fire, "target_id": target_id}

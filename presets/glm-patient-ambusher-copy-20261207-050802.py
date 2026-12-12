# -*- coding: utf-8 -*-
# Tank Arena 顶级策略：生存优先 · 弹道预测 · 风筝站位 · 弹药经济
import math

TICK = 0.05
BOX, BODY, TANK_BOX, FORT_BOX, MUZZLE = 18.0, 15.0, 30.0, 40.0, 22.0
SQ = math.sqrt(0.5)
DIRS = {"N": (0.0, -1.0), "NE": (1.0, -1.0), "E": (1.0, 0.0), "SE": (1.0, 1.0),
        "S": (0.0, 1.0), "SW": (-1.0, 1.0), "W": (-1.0, 0.0), "NW": (-1.0, -1.0),
        "STAY": (0.0, 0.0)}
ORDER = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "STAY")
M = {"tl": None, "pos": {}, "vel": {}, "spd": 125.0, "bspd": 340.0,
     "lx": None, "ly": None, "stuck": 0}


def _dir_to(x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "STAY"
    i = int(math.floor(math.atan2(dy, dx) / (math.pi / 4.0) + 0.5)) % 8
    return ("E", "SE", "S", "SW", "W", "NW", "N", "NE")[i]


def _blocked(x, y, half, walls, W, H):
    if x - half < 0 or y - half < 0 or x + half > W or y + half > H:
        return True
    for wx, wy, ww, wh in walls:
        if x + half > wx and x - half < wx + ww and y + half > wy and y - half < wy + wh:
            return True
    return False


def _step(x, y, mv, spd, walls, W, H):
    """完全复刻引擎 move_tank：对角归一化 + 撞墙滑行"""
    dx, dy = DIRS[mv]
    if dx and dy:
        dx *= SQ
        dy *= SQ
    dx *= spd * TICK
    dy *= spd * TICK
    if not _blocked(x + dx, y + dy, BODY, walls, W, H):
        return x + dx, y + dy
    if dx and not _blocked(x + dx, y, BODY, walls, W, H):
        return x + dx, y
    if dy and not _blocked(x, y + dy, BODY, walls, W, H):
        return x, y + dy
    return x, y


def _touch(x, y, walls, W, H):
    if x <= 17 or y <= 17 or x >= W - 17 or y >= H - 17:
        return True
    for wx, wy, ww, wh in walls:
        if x + 17 > wx and x - 17 < wx + ww + 2 and y + 17 > wy and y - 17 < wy + wh + 2:
            return True
    return False


def _seg_clear(x1, y1, x2, y2, rects, pad=0.0):
    """Liang-Barsky 线段-矩形检测；True=通畅"""
    dx, dy = x2 - x1, y2 - y1
    for rx, ry, rw, rh in rects:
        wx, wy = rx - pad, ry - pad
        ww, hh = rw + 2 * pad, rh + 2 * pad
        lo, hi, ok = 0.0, 1.0, True
        for p, q in ((-dx, x1 - wx), (dx, wx + ww - x1), (-dy, y1 - wy), (dy, wy + hh - y1)):
            if abs(p) < 1e-12:
                if q < 0:
                    ok = False
                    break
                continue
            r = q / p
            if p < 0:
                if r > hi:
                    ok = False
                    break
                if r > lo:
                    lo = r
            else:
                if r < lo:
                    ok = False
                    break
                if r < hi:
                    hi = r
        if ok and lo <= hi:
            return False
    return True


def _death_t(x, y, vx, vy, walls, W, H, ignore):
    """子弹撞墙/出界时刻"""
    t = 1e9
    if vx > 1e-9:
        t = min(t, (W - x) / vx)
    elif vx < -1e-9:
        t = min(t, -x / vx)
    if vy > 1e-9:
        t = min(t, (H - y) / vy)
    elif vy < -1e-9:
        t = min(t, -y / vy)
    if ignore:
        return t
    for wx, wy, ww, wh in walls:
        tx1 = (wx - x) / vx if abs(vx) > 1e-12 else -1e18
        tx2 = (wx + ww - x) / vx if abs(vx) > 1e-12 else 1e18
        ty1 = (wy - y) / vy if abs(vy) > 1e-12 else -1e18
        ty2 = (wy + wh - y) / vy if abs(vy) > 1e-12 else 1e18
        te = max(min(tx1, tx2), min(ty1, ty2))
        tl = min(max(tx1, tx2), max(ty1, ty2))
        if te < tl and 0.0 < te < t:
            t = te
    return t


def _clear(bx, by, vx, vy, tdie, px, py, t0, t1):
    """[t0,t1] 内子弹与点 (px,py) 的最小方形间距；负数=会被命中"""
    if t0 >= tdie:
        return 999.0
    t1 = min(t1, tdie)
    ax, ay = bx - px, by - py
    ts = [t0, t1]
    if abs(vx) > 1e-9:
        t = -ax / vx
        if t0 < t < t1:
            ts.append(t)
    if abs(vy) > 1e-9:
        t = -ay / vy
        if t0 < t < t1:
            ts.append(t)
    for s in (1.0, -1.0):
        den = vx - s * vy
        if abs(den) > 1e-9:
            t = (s * ay - ax) / den
            if t0 < t < t1:
                ts.append(t)
    best = 1e9
    for t in ts:
        d = max(abs(ax + vx * t), abs(ay + vy * t)) - BOX
        if d < best:
            best = d
    return best


def _rel_miss(sx, sy, bvx, bvy, tx, ty, tvx, tvy, tmax):
    """子弹与目标做相对运动，求最小方形间距（预测脱靶量）"""
    ax, ay = sx - tx, sy - ty
    rvx, rvy = bvx - tvx, bvy - tvy
    ts = [0.0, tmax]
    if abs(rvx) > 1e-9:
        t = -ax / rvx
        if 0.0 < t < tmax:
            ts.append(t)
    if abs(rvy) > 1e-9:
        t = -ay / rvy
        if 0.0 < t < tmax:
            ts.append(t)
    for s in (1.0, -1.0):
        den = rvx - s * rvy
        if abs(den) > 1e-9:
            t = (s * ay - ax) / den
            if 0.0 < t < tmax:
                ts.append(t)
    best = 1e9
    for t in ts:
        d = max(abs(ax + rvx * t), abs(ay + rvy * t))
        if d < best:
            best = d
    return best


def _pick_target(me, foes, walls, forts):
    best, bs = None, -1e9
    mx, my = me["x"], me["y"]
    frects = [(f["x"] - 27, f["y"] - 27, 54.0, 54.0) for f in forts]
    for e in foes:
        dx, dy = e["x"] - mx, e["y"] - my
        d = math.hypot(dx, dy)
        if d < 1.0 or d > 480:
            continue
        ux, uy = dx / d, dy / d
        sx, sy = mx + ux * MUZZLE, my + uy * MUZZLE
        if not _seg_clear(sx, sy, e["x"], e["y"], walls, 1.0):
            continue
        if frects and not _seg_clear(sx, sy, e["x"], e["y"], frects):
            continue
        vx, vy = M["vel"].get(e["id"], (0.0, 0.0))
        sp = math.hypot(vx, vy)
        if sp > 220:
            vx *= 220.0 / sp
            vy *= 220.0 / sp
            sp = 220.0
        miss = _rel_miss(sx, sy, ux * M["bspd"], uy * M["bspd"],
                         e["x"], e["y"], vx, vy, d / M["bspd"] + 0.3)
        et = e.get("hp", 100)
        val = 3.2 if et <= 25 else (1.8 if et <= 50 else 0.9)
        if e.get("kills", 0) >= 2:
            val += 0.7                      # 打压击杀榜首
        if sp > 25 and (vx * ux + vy * uy) / sp > 0.55:
            val += 1.0                      # 正在直线冲向我 → 必中
        score = val + 2.4 * max(0.0, 1.0 - miss / 32.0) - d / 1200.0
        if score > bs:
            bs, best = score, (e, miss, d)
    return best


def _goal(me, foes, forts, walls, W, H, frame, tgt, hp):
    """势场法算战术目标点"""
    x, y = me["x"], me["y"]
    vx = vy = 0.0
    for wx, wy, ww, wh in walls:
        cx = min(max(x, wx), wx + ww)
        cy = min(max(y, wy), wy + wh)
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy)
        if 1e-6 < d < 80:
            s = (80 - d) / 80 * 4.0
            vx += dx / d * s
            vy += dy / d * s
    m = 90.0
    if x < m:
        vx += (m - x) / m * 4.0
    if x > W - m:
        vx -= (x - (W - m)) / m * 4.0
    if y < m:
        vy += (m - y) / m * 4.0
    if y > H - m:
        vy -= (y - (H - m)) / m * 4.0
    for f in forts:
        dx, dy = x - f["x"], y - f["y"]
        d = math.hypot(dx, dy)
        if 1e-6 < d < 250:
            s = (250 - d) / 250 * 10.0
            vx += dx / d * s
            vy += dy / d * s
    for e in foes:
        d = math.hypot(e["x"] - x, e["y"] - y)
        if 1e-6 < d < 210:
            s = (210 - d) / 210 * 5.0
            vx += (x - e["x"]) / d * s
            vy += (y - e["y"]) / d * s
    ref = tgt[0] if tgt else min(foes, key=lambda e: math.hypot(e["x"] - x, e["y"] - y))
    dx, dy = ref["x"] - x, ref["y"] - y
    d = max(1e-6, math.hypot(dx, dy))
    ux, uy = dx / d, dy / d
    if hp <= 25:
        lo, hi = 250.0, 390.0
    else:
        et = ref.get("hp", 100)
        lo, hi = (150.0, 245.0) if et <= 25 else ((180.0, 275.0) if et <= 50 else (210.0, 325.0))
    sgn = 1.0 if (frame // 26) % 2 == 0 else -1.0
    if M["stuck"] > 8:
        sgn = -sgn
    if d > hi:                       # 太远：螺旋逼近（避免纯径向，防被瞄准）
        vx += ux * 2.2 - uy * 0.9 * sgn
        vy += uy * 2.2 + ux * 0.9 * sgn
    elif d < lo:                     # 太近：拉开
        vx += -ux * 2.8 - uy * 1.1 * sgn
        vy += -uy * 2.8 + ux * 1.1 * sgn
    else:                            # 理想射程：绕圈，自身横向机动
        vx += -uy * 1.4 * sgn
        vy += ux * 1.4 * sgn
    if abs(vx) + abs(vy) < 1e-6:
        vx, vy = W * 0.5 - x, H * 0.5 - y
    gx = min(max(x + vx * 62.0, 46.0), W - 46.0)
    gy = min(max(y + vy * 62.0, 46.0), H - 46.0)
    return gx, gy


def _choose(me, foes, forts, walls, W, H, goal, state, hp):
    """9 方向 x 14 帧轨迹推演，选风险最低的方向"""
    x, y = me["x"], me["y"]
    spd = M["spd"]
    bl = []
    for b in state.get("bullets", []):
        if b.get("owner_id") == me.get("id"):
            continue
        bx, by = float(b["x"]), float(b["y"])
        vx, vy = float(b.get("vx", 0)), float(b.get("vy", 0))
        if math.hypot(vx, vy) < 1e-6:
            continue
        rx, ry = x - bx, y - by
        dist = math.hypot(rx, ry)
        if rx * vx + ry * vy <= 0 and dist > 60:
            continue                                  # 已经飞远
        if dist > 520:
            continue
        td = _death_t(bx, by, vx, vy, walls, W, H, bool(b.get("ignore_walls")))
        if td > 0.02:
            bl.append((bx, by, vx, vy, td))
    ep = [(e["x"], e["y"]) + M["vel"].get(e["id"], (0.0, 0.0)) for e in foes]
    lowhp = 1.0 if hp <= 25 else 0.0
    best, bkey = "STAY", None
    for mv in ORDER:
        px, py = x, y
        bb = bt = bf = wt = 0.0
        for k in range(1, 15):
            px, py = _step(px, py, mv, spd, walls, W, H)
            t1 = k * TICK
            t0 = t1 - TICK
            for bx, by, vx, vy, td in bl:
                c = _clear(bx, by, vx, vy, td, px, py, t0, t1)
                if c < 0:
                    bb += 1.0
                elif c < 12:
                    bb += 0.05 * (12 - c)
            if k <= 4:
                for ex, ey, evx, evy in ep:
                    qx, qy = ex + evx * t1, ey + evy * t1
                    c = max(abs(px - qx), abs(py - qy)) - TANK_BOX
                    if c < 0:
                        bt += 1.0
                    elif c < 16:
                        bt += 0.1 * (16 - c)
                for f in forts:
                    if max(abs(px - f["x"]), abs(py - f["y"])) - FORT_BOX < 0:
                        bf += 1.0
            if _touch(px, py, walls, W, H):
                wt += 1.0
        prog = math.hypot(px - goal[0], py - goal[1])
        key = (-800.0 * bb - 800.0 * bt - 800.0 * bf
               - (0.9 + 3.0 * lowhp) * wt - 0.12 * prog)
        if bkey is None or key > bkey:
            bkey, best = key, mv
    return best


def _decide(state):
    me = state.get("me") or {}
    if not me.get("alive"):
        return {"move": "STAY", "fire": False, "target_id": None}
    W = float(state.get("map_width", 960))
    H = float(state.get("map_height", 600))
    walls = [(float(a["x"]), float(a["y"]), float(a["w"]), float(a["h"]))
             for a in state.get("walls", [])]
    frame = int(state.get("frame_id", 0))
    tl = float(state.get("time_left", 90))

    dt = TICK
    if M["tl"] is not None:
        d = M["tl"] - tl
        if 0.002 < d < 0.4:
            dt = d
    M["tl"] = tl

    # 敌人速度记忆（EMA 平滑）
    cur = {}
    for e in state.get("enemies", []):
        if not e.get("fortress"):
            cur[e["id"]] = (e["x"], e["y"])
    if dt > 1e-6:
        for k, p in cur.items():
            q = M["pos"].get(k)
            if q is not None:
                nvx, nvy = (p[0] - q[0]) / dt, (p[1] - q[1]) / dt
                ov = M["vel"].get(k, (0.0, 0.0))
                M["vel"][k] = (0.62 * nvx + 0.38 * ov[0], 0.62 * nvy + 0.38 * ov[1])
    M["pos"] = cur

    # 自身速度标定 + 卡死检测
    if M["lx"] is not None and dt > 1e-6:
        disp = math.hypot(me["x"] - M["lx"], me["y"] - M["ly"])
        if disp > 0.4:
            M["spd"] = 0.75 * M["spd"] + 0.25 * (disp / dt)
            M["stuck"] = 0
        else:
            M["stuck"] += 1
    M["lx"], M["ly"] = me["x"], me["y"]

    # 子弹速度标定
    for b in state.get("bullets", []):
        s = math.hypot(float(b.get("vx", 0)), float(b.get("vy", 0)))
        if s > 1.0:
            M["bspd"] = 0.85 * M["bspd"] + 0.15 * s
            break

    foes = [e for e in state.get("enemies", []) if not e.get("fortress")]
    forts = [e for e in state.get("enemies", []) if e.get("fortress")]
    if not foes:
        return {"move": "STAY", "fire": False, "target_id": None}

    hp = float(me.get("hp", 100))
    ammo = me.get("ammo")
    infinite = bool(me.get("ammo_infinite")) or ammo is None

    # 残局：1v1 且血量劣势时贴脸撞车，双方阵亡=平局，对手拿不到分
    if len(foes) == 1 and hp <= 25 and foes[0].get("hp", 100) >= 60:
        e = foes[0]
        if math.hypot(e["x"] - me["x"], e["y"] - me["y"]) < 95:
            return {"move": _dir_to(me["x"], me["y"], e["x"], e["y"]),
                    "fire": True, "target_id": e["id"]}

    tgt = _pick_target(me, foes, walls, forts)
    fire, tid = False, None
    if tgt is not None and me.get("cooldown_ready"):
        e, miss, dist = tgt
        et = e.get("hp", 100)
        thr = 17.0 if dist < 150 else (13.5 if dist < 280 else (10.5 if dist < 380 else 8.0))
        if et <= 25:
            thr += 5.0
        if miss <= thr:
            ok = True
            if not infinite:
                reserve = 0 if tl < 12 else (2 if tl < 30 else 4)
                if ammo <= 0 or (ammo <= reserve and et > 25):
                    ok = False
            fire, tid = ok, e["id"]

    goal = _goal(me, foes, forts, walls, W, H, frame, tgt, hp)
    mv = _choose(me, foes, forts, walls, W, H, goal, state, hp)
    return {"move": mv, "fire": fire, "target_id": tid}


def decide(state):
    try:
        a = _decide(state)
        if not isinstance(a, dict):
            raise ValueError("bad action")
        mv = a.get("move", "STAY")
        if mv not in DIRS:
            mv = "STAY"
        return {"move": mv, "fire": bool(a.get("fire")), "target_id": a.get("target_id")}
    except Exception:
        return {"move": "STAY", "fire": False, "target_id": None}
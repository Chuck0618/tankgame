# -*- coding: utf-8 -*-
# =====================================================================
# Tank Arena 致胜策略  (decide(state) -> {"move","fire","target_id"})
# 设计目标：存活优先 + 弹道规避 + 风筝走位 + 智能选靶 + 弹药经济
# 兼容默认引擎：tick=0.05s，八方向+撞墙滑行，碰撞伤害200，墙体伤害仅在
#   wall_touching 时生效，中央堡垒穿墙三发散射且不可被攻击。
# 直接把本文件内容贴到控制面板 Player code 编辑器（或存为 presets/*.py），
#   保存为自定义预设即可参战。全局函数 decide 为唯一入口。
# =====================================================================
import math

# ---- 引擎常量（与 C++ 引擎对齐） ----
TICK       = 0.05          # 每帧时长(秒)
SQ         = math.sqrt(0.5)
TANK_HALF  = 15.0          # 坦克碰撞体半宽
BULLET_HALF= 6.0           # 子弹碰撞体半宽
FORT_HALF  = 27.0          # 堡垒碰撞体半宽
MUZZLE     = 22.0          # 炮口距中心
TANK_SPD   = 125.0         # 坦克速度(px/s) 估计值
BUL_SPD    = 340.0         # 子弹速度(px/s) 估计值
WALL_MARGIN= 17.0          # 触发墙体伤害的贴身阈值

DIRS = {"N": (0.0, -1.0), "NE": (1.0, -1.0), "E": (1.0, 0.0), "SE": (1.0, 1.0),
        "S": (0.0, 1.0), "SW": (-1.0, 1.0), "W": (-1.0, 0.0), "NW": (-1.0, -1.0),
        "STAY": (0.0, 0.0)}
ORDER = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

# ---- 跨帧记忆（客户端进程内常驻，用于测速/卡墙/绕圈相位） ----
_M = {"pos": {}, "vel": {}, "lpos": None, "stuck": 0, "phase": 0}


# =====================================================================
# 基础几何工具
# =====================================================================
def _dir_to(dx, dy):
    """把方向向量映射为八方向标签。"""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "STAY"
    i = int(math.floor(math.atan2(dy, dx) / (math.pi / 4.0) + 0.5)) % 8
    return ("E", "SE", "S", "SW", "W", "NW", "N", "NE")[i]


def _blocked(x, y, half, walls, W, H):
    """点(x,y)处半径half的方框是否越界或压墙。"""
    if x - half < 0 or y - half < 0 or x + half > W or y + half > H:
        return True
    for wx, wy, ww, wh in walls:
        if (x + half > wx and x - half < wx + ww and
                y + half > wy and y - half < wy + wh):
            return True
    return False


def _step(x, y, mv, walls, W, H):
    """复刻引擎单帧移动：对角归一化 + 撞墙沿轴滑行。"""
    dx, dy = DIRS[mv]
    if dx and dy:
        dx *= SQ
        dy *= SQ
    dx *= TANK_SPD * TICK
    dy *= TANK_SPD * TICK
    if not _blocked(x + dx, y + dy, TANK_HALF, walls, W, H):
        return x + dx, y + dy
    if dx and not _blocked(x + dx, y, TANK_HALF, walls, W, H):
        return x + dx, y
    if dy and not _blocked(x, y + dy, TANK_HALF, walls, W, H):
        return x, y + dy
    return x, y


def _seg_clear(x1, y1, x2, y2, rects, pad=0.0):
    """Liang-Barsky：线段是否不被任一矩形阻挡（True=通畅）。"""
    dx, dy = x2 - x1, y2 - y1
    for rx, ry, rw, rh in rects:
        wx, wy = rx - pad, ry - pad
        ww, hh = rw + 2 * pad, rh + 2 * pad
        lo, hi, ok = 0.0, 1.0, True
        for p, q in ((-dx, x1 - wx), (dx, wx + ww - x1),
                     (-dy, y1 - wy), (dy, wy + hh - y1)):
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


def _bullet_death_t(bx, by, vx, vy, walls, W, H, ignore):
    """子弹撞墙/出界时刻（秒），ignore=True 时只算出界。"""
    t = 1e9
    if vx > 1e-9:
        t = min(t, (W - bx) / vx)
    elif vx < -1e-9:
        t = min(t, -bx / vx)
    if vy > 1e-9:
        t = min(t, (H - by) / vy)
    elif vy < -1e-9:
        t = min(t, -by / vy)
    if ignore:
        return max(t, 0.0)
    for wx, wy, ww, wh in walls:
        tx1 = (wx - bx) / vx if abs(vx) > 1e-12 else -1e18
        tx2 = (wx + ww - bx) / vx if abs(vx) > 1e-12 else 1e18
        ty1 = (wy - by) / vy if abs(vy) > 1e-12 else -1e18
        ty2 = (wy + wh - by) / vy if abs(vy) > 1e-12 else 1e18
        te = max(min(tx1, tx2), min(ty1, ty2))
        tl = min(max(tx1, tx2), max(ty1, ty2))
        if te < tl and 0.0 < te < t:
            t = te
    return max(t, 0.0)


def _min_gap_over(px, py, bx, by, vx, vy, t0, t1):
    """[t0,t1]内子弹与我(定点px,py)的最小切比雪夫间距(方框近似)。"""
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
    best = 1e9
    for t in ts:
        d = max(abs(ax + vx * t), abs(ay + vy * t)) - (TANK_HALF + BULLET_HALF)
        if d < best:
            best = d
    return best


# =====================================================================
# 状态解析
# =====================================================================
def _parse(state):
    me = state.get("me", {})
    W = float(state.get("map_width", 960) or 960)
    H = float(state.get("map_height", 600) or 600)
    walls = [(float(w.get("x", 0)), float(w.get("y", 0)),
              float(w.get("w", 0)), float(w.get("h", 0)))
             for w in state.get("walls", [])]
    frame = int(state.get("frame_id", 0) or 0)
    foes, forts = [], []
    cur = {}
    for e in state.get("enemies", []):
        if not e.get("alive"):
            continue
        rec = {"id": e.get("id"), "x": float(e.get("x", 0)), "y": float(e.get("y", 0)),
               "hp": float(e.get("hp", 100) or 100),
               "max_hp": float(e.get("max_hp", 100) or 100),
               "kills": int(e.get("kills", 0) or 0)}
        cur[e.get("id")] = (rec["x"], rec["y"])
        if e.get("fortress"):
            forts.append(rec)
        else:
            foes.append(rec)
    # 估计敌人速度（用上一帧位置差分）
    prev = _M["pos"]
    for e in foes + forts:
        pv = prev.get(e["id"])
        if pv is not None:
            vx = (e["x"] - pv[0]) / TICK
            vy = (e["y"] - pv[1]) / TICK
            sp = math.hypot(vx, vy)
            if sp > TANK_SPD * 1.6:                 # 剔除瞬移噪声
                vx, vy = 0.0, 0.0
            _M["vel"][e["id"]] = (vx, vy)
        else:
            _M["vel"].setdefault(e["id"], (0.0, 0.0))
    _M["pos"] = cur
    return me, foes, forts, walls, W, H, frame


def _update_me_state(me):
    """记录自身位置用于卡墙检测。"""
    lp = _M["lpos"]
    if lp is not None:
        moved = math.hypot(me["x"] - lp[0], me["y"] - lp[1])
        _M["stuck"] = _M["stuck"] + 1 if moved < 1.0 else 0
    _M["lpos"] = (me["x"], me["y"])


# =====================================================================
# 目标选择（跳过堡垒，视线+距离+血量+击杀权重）
# =====================================================================
def _pick_target(me, foes, walls, frects):
    mx, my = float(me.get("x", 0)), float(me.get("y", 0))
    best, best_score = None, -1e9
    for e in foes:
        dx, dy = e["x"] - mx, e["y"] - my
        d = math.hypot(dx, dy)
        if d < 1.0 or d > 520.0:
            continue
        ux, uy = dx / d, dy / d
        sx, sy = mx + ux * MUZZLE, my + uy * MUZZLE
        if not _seg_clear(sx, sy, e["x"], e["y"], walls, 1.0):
            continue
        if frects and not _seg_clear(sx, sy, e["x"], e["y"], frects, 2.0):
            continue
        score = 0.0
        hp_ratio = e["hp"] / max(e["max_hp"], 1.0)
        score += (1.0 - hp_ratio) * 60.0                 # 残血优先(补刀)
        if e["hp"] <= 25:
            score += 40.0                                # 一发带走
        score += max(0.0, (520.0 - d) / 520.0) * 20.0    # 近距优先
        score += min(e["kills"], 5) * 6.0                # 压制击杀榜首
        score += 12.0 if d < 300.0 else 0.0
        if score > best_score:
            best_score, best = score, e
    return best


# =====================================================================
# 战术目标点：势场法(斥力墙/边界/堡垒/敌 + 风筝距离带引力)
# =====================================================================
def _goal_point(me, foes, forts, walls, W, H, tgt, my_hp):
    x, y = float(me.get("x", 0)), float(me.get("y", 0))
    vx = vy = 0.0
    for wx, wy, ww, wh in walls:                       # 墙体斥力
        cx = min(max(x, wx), wx + ww)
        cy = min(max(y, wy), wy + wh)
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy)
        if 1e-6 < d < 85:
            s = (85 - d) / 85 * 4.0
            vx += dx / d * s
            vy += dy / d * s
    m = 95.0                                           # 边界斥力
    if x < m:
        vx += (m - x) / m * 4.0
    if x > W - m:
        vx -= (x - (W - m)) / m * 4.0
    if y < m:
        vy += (m - y) / m * 4.0
    if y > H - m:
        vy -= (y - (H - m)) / m * 4.0
    for f in forts:                                    # 堡垒强斥力
        dx, dy = x - f["x"], y - f["y"]
        d = math.hypot(dx, dy)
        if 1e-6 < d < 260:
            s = (260 - d) / 260 * 11.0
            vx += dx / d * s
            vy += dy / d * s
    for e in foes:                                     # 敌人中等斥力(保持间距)
        d = math.hypot(e["x"] - x, e["y"] - y)
        if 1e-6 < d < 210:
            s = (210 - d) / 210 * 5.0
            vx += (x - e["x"]) / d * s
            vy += (y - e["y"]) / d * s
    ref = tgt if tgt else (min(foes, key=lambda e: math.hypot(e["x"] - x, e["y"] - y)) if foes else None)
    if ref is not None:
        dx, dy = ref["x"] - x, ref["y"] - y
        d = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / d, dy / d
        if my_hp <= 28:                                # 我残血：拉远风筝
            lo, hi = 270.0, 410.0
        else:
            er = ref.get("hp", 100) / max(ref.get("max_hp", 100), 1.0)
            lo, hi = (150.0, 250.0) if er <= 0.35 else (185.0, 300.0)
        _M["phase"] += 1
        sgn = -1.0 if (_M["phase"] // 34) % 2 == 0 else 1.0
        if _M["stuck"] > 6:
            sgn = -sgn
        if d > hi:                                     # 太远：螺旋逼近
            vx += ux * 2.3 - uy * 0.9 * sgn
            vy += uy * 2.3 + ux * 0.9 * sgn
        elif d < lo:                                   # 太近：拉开+侧移
            vx += -ux * 2.8 - uy * 1.1 * sgn
            vy += -uy * 2.8 + ux * 1.1 * sgn
        else:                                          # 理想射程：环绕机动
            vx += -uy * 1.5 * sgn
            vy += ux * 1.5 * sgn
    if abs(vx) + abs(vy) < 1e-6:
        vx, vy = W * 0.5 - x, H * 0.5 - y
    gx = min(max(x + vx * 62.0, 55.0), W - 55.0)
    gy = min(max(y + vy * 62.0, 55.0), H - 55.0)
    return gx, gy


# =====================================================================
# 脱墙方向（仅 wall_touching 时强制逃离伤害带）
# =====================================================================
def _wall_escape_vec(me, walls, W, H):
    x, y = float(me.get("x", 0)), float(me.get("y", 0))
    rx = ry = 0.0
    m = 80.0
    if x < m:
        rx += (m - x) / m
    if x > W - m:
        rx -= (x - (W - m)) / m
    if y < m:
        ry += (m - y) / m
    if y > H - m:
        ry -= (y - (H - m)) / m
    for wx, wy, ww, wh in walls:
        cx = min(max(x, wx), wx + ww)
        cy = min(max(y, wy), wy + wh)
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy)
        if d < 1e-6:
            rx += 1.0
            ry += 1.0
        elif d < m:
            f = (m - d) / m
            rx += dx / d * f
            ry += dy / d * f
    return rx, ry


# =====================================================================
# 主决策：9方向×N帧轨迹推演，选综合风险最低方向
# =====================================================================
def _choose_move(me, foes, forts, walls, W, H, frame, tgt, my_hp):
    x, y = float(me.get("x", 0)), float(me.get("y", 0))
    my_id = me.get("id")
    gx, gy = _goal_point(me, foes, forts, walls, W, H, tgt, my_hp)
    touching = bool(me.get("wall_touching"))

    # 收集敌方子弹威胁(排除自弹)
    bl = []
    for b in state_cache["bullets"]:
        if b.get("owner_id") == my_id:
            continue
        bx, by = float(b.get("x", 0)), float(b.get("y", 0))
        vx, vy = float(b.get("vx", 0)), float(b.get("vy", 0))
        if math.hypot(vx, vy) < 1e-6:
            continue
        dist = math.hypot(x - bx, y - by)
        if dist > 560.0:
            continue
        td = _bullet_death_t(bx, by, vx, vy, walls, W, H, bool(b.get("ignore_walls")))
        if td > 0.02:
            bl.append((bx, by, vx, vy, td))

    # 敌人/堡垒未来位置(线性外推)
    ep = []
    for e in foes:
        vx, vy = _M["vel"].get(e["id"], (0.0, 0.0))
        ep.append((e["x"], e["y"], vx, vy))
    fp = [(f["x"], f["y"]) for f in forts]

    HORIZON = 14
    best_mv, best_cost = "STAY", None
    for mv in ORDER + ("STAY",):
        px, py = x, y
        cost = 0.0
        for k in range(1, HORIZON + 1):
            px, py = _step(px, py, mv, walls, W, H)
            t1 = k * TICK
            t0 = t1 - TICK
            # 子弹风险
            for bx, by, vx, vy, td in bl:
                tt = min(t1, td)
                if tt <= t0:
                    continue
                g = _min_gap_over(px, py, bx, by, vx, vy, t0, tt)
                if g < 0:
                    cost += 6.0
                elif g < 12:
                    cost += (12 - g) * 0.15
            # 敌体碰撞(致命)
            if k <= 5:
                for ex, ey, evx, evy in ep:
                    qx, qy = ex + evx * t1, ey + evy * t1
                    c = max(abs(px - qx), abs(py - qy)) - (2 * TANK_HALF)
                    if c < 0:
                        cost += 8.0
                    elif c < 16:
                        cost += (16 - c) * 0.25
            for fpx, fpy in fp:
                c = max(abs(px - fpx), abs(py - fpy)) - (TANK_HALF + FORT_HALF)
                if c < 0:
                    cost += 10.0
                elif c < 18:
                    cost += (18 - c) * 0.3
        # 脱墙奖励
        if touching:
            rx, ry = _wall_escape_vec(me, walls, W, H)
            ddx, ddy = DIRS[mv]
            align = ddx * rx + ddy * ry
            cost -= align * 5.0
        # 目标引力(越靠近战术目标点越好)
        d_end = math.hypot(px - gx, py - gy)
        d_start = math.hypot(x - gx, y - gy)
        cost += d_end * 0.020 - d_start * 0.020
        cost -= d_end * 0.0
        # 角落惩罚(减少被逼到角落)
        if px < 45 or py < 45 or px > W - 45 or py > H - 45:
            cost += 1.5
        if mv == "STAY":
            cost += 0.35                          # 尽量别原地
        if best_cost is None or cost < best_cost:
            best_cost, best_mv = cost, mv
    return best_mv


# =====================================================================
# 入口
# =====================================================================
state_cache = {"bullets": []}


def decide(state):
    safe = {"move": "STAY", "fire": False, "target_id": None}
    try:
        me = state.get("me", {})
        if not me.get("alive"):
            return safe
        _update_me_state(me)
        me, foes, forts, walls, W, H, frame = _parse(state)
        state_cache["bullets"] = state.get("bullets", [])

        ammo = me.get("ammo")
        ammo_inf = me.get("ammo_infinite", False) or ammo is None

        tgt = _pick_target(me, foes, walls,
                           [(f["x"] - FORT_HALF, f["y"] - FORT_HALF,
                             2 * FORT_HALF, 2 * FORT_HALF) for f in forts])

        # 存活：残血且被多个敌人夹击时优先脱身
        my_hp = float(me.get("hp", 100) or 100)
        mv = _choose_move(me, foes, forts, walls, W, H, frame, tgt, my_hp)

        # 开火决策
        fire = False
        tid = tgt["id"] if tgt else None
        if me.get("cooldown_ready") and tgt is not None:
            d = math.hypot(tgt["x"] - me["x"], tgt["y"] - me["y"])
            if d <= 500.0:
                if ammo_inf:
                    fire = True
                elif ammo > 3:
                    fire = True
                elif ammo > 0 and d < 200.0:        # 弹药吃紧只打近战自卫
                    fire = True
        return {"move": mv, "fire": fire, "target_id": tid}
    except Exception:
        return safe

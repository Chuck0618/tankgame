# -*- coding: utf-8 -*-
"""Tank Arena strategy v8 - built only from measured replay data (16 matches, 9052 frames).

Measured facts that set every constant below:
  * points rule: alive > kills > hp  (so surviving is worth more than any duel)
  * hit rate by range: <100px 72.7%, 100-150 13.2%, 150-200 12.4%,
    200-280 7.2%, 280-400 5.3%, 400-600 2.8%, >600 0%   => stay far
  * 78% of player bullets end on a wall (1270 of 1635)   => keep walls between us
  * 83% of kills land on a target already at <=25 hp     => finish the wounded
  * 16 of 36 deaths happen inside the first 200 frames   => survive the opening
  * fortress bullets have ignore_walls=true, 3-round burst, random target
  * wall proximity damage only inside 2px of the 15px half-width band
  * state exposes no ghosts, so ghosts are handled by never camping still
"""
import math

TICK = 0.05
STEP = 6.0
R_DIAG = 0.7071067811865476
TANK_R = 15.0
EDGE = 23.0
BLT_R = 21.0
BLT_SOFT = 46.0
LOOK = 13
SAFE = 250.0
MINR = 175.0
FAR = 430.0
FORT_SAFE = 300.0
FORT_BODY = 140.0
FIRE_R = 285.0
FINISH_R = 360.0
QUIET_R = 70.0
MIN_FIRE_DIST = 150.0
FINISH_HP = 25.0
AIM_TOL = 0.50
RESERVE = 12.0
UNIT = {'N': (0.0, -1.0), 'NE': (R_DIAG, -R_DIAG), 'E': (1.0, 0.0),
        'SE': (R_DIAG, R_DIAG), 'S': (0.0, 1.0), 'SW': (-R_DIAG, R_DIAG),
        'W': (-1.0, 0.0), 'NW': (-R_DIAG, -R_DIAG), 'STAY': (0.0, 0.0)}
CODES = ('N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW')


def decide(state):
    try:
        return _decide(state or {})
    except Exception:
        return {'move': 'STAY', 'fire': False, 'target_id': None}


def _f(v, d=0.0):
    try:
        x = float(v)
        return x if x == x and abs(x) != float('inf') else d
    except Exception:
        return d


def _seg_hit(ax, ay, bx, by, walls):
    dx = bx - ax
    dy = by - ay
    ln = math.hypot(dx, dy)
    if ln < 1e-6:
        return False
    ux = dx / ln
    uy = dy / ln
    steps = int(min(40.0, max(2.0, ln / 22.0)))
    for i in range(1, steps + 1):
        t = ln * i / steps
        px = ax + ux * t
        py = ay + uy * t
        for (wx, wy, ww, wh) in walls:
            if wx <= px <= wx + ww and wy <= py <= wy + wh:
                return True
    return False


def _blocked_now(x, y, walls, W, H, pad=EDGE):
    if x < pad or y < pad or x > W - pad or y > H - pad:
        return True
    for (wx, wy, ww, wh) in walls:
        cx = wx if x < wx else (wx + ww if x > wx + ww else x)
        cy = wy if y < wy else (wy + wh if y > wy + wh else y)
        if (x - cx) * (x - cx) + (y - cy) * (y - cy) < pad * pad:
            return True
    return False


def _d3(ax, ay, bx, by):
    return math.hypot(bx - ax, by - ay)


def _decide(state):
    me = state.get('me') or {}
    if not me.get('alive'):
        return {'move': 'STAY', 'fire': False, 'target_id': None}
    mx = _f(me.get('x'))
    my = _f(me.get('y'))
    hp = _f(me.get('hp'), 80.0)
    ammo = _f(me.get('ammo'), 75.0)
    ammo_inf = bool(me.get('ammo_infinite'))
    ready = bool(me.get('cooldown_ready'))
    touch = bool(me.get('wall_touching'))
    tac = _f(me.get('turret_angle'))
    W = _f(state.get('map_width'), 960.0)
    H = _f(state.get('map_height'), 600.0)
    tl = _f(state.get('time_left'), 90.0)
    walls = []
    for w in (state.get('walls') or []):
        try:
            walls.append((_f(w.get('x')), _f(w.get('y')),
                          _f(w.get('w')), _f(w.get('h'))))
        except Exception:
            pass

    foes = []
    forts = []
    for e in (state.get('enemies') or []):
        if not e.get('alive'):
            continue
        if e.get('fortress'):
            forts.append((e['id'], _f(e.get('x')), _f(e.get('y'))))
        else:
            d = _f(e.get('distance'), -1.0)
            ex = _f(e.get('x'))
            ey = _f(e.get('y'))
            if d < 0:
                d = math.hypot(ex - mx, ey - my)
            foes.append((e['id'], ex, ey, _f(e.get('hp')), d))

    fort_blt = []
    ply_blt = []
    mine = me.get('id')
    for b in (state.get('bullets') or []):
        rec = (_f(b.get('x')), _f(b.get('y')), _f(b.get('vx')), _f(b.get('vy')),
               b.get('owner_id'))
        if rec[4] == mine:
            continue
        if b.get('ignore_walls'):
            fort_blt.append(rec)
        else:
            ply_blt.append(rec)

    endgame = tl < 20.0
    safe = SAFE + (70.0 if endgame else 0.0)
    if hp <= 30.0:
        safe += 60.0

    def bullet_cost(px, py):
        c = 0.0
        for rec in fort_blt:
            bx, by, vx, vy, _ = rec
            for k in range(1, LOOK + 1):
                t = TICK * k
                dx = px - (bx + vx * t)
                dy = py - (by + vy * t)
                dd = math.hypot(dx, dy)
                if dd < BLT_R:
                    c += 9000.0 / k
                elif dd < BLT_SOFT:
                    c += 900.0 * (BLT_SOFT - dd) / BLT_SOFT / k
        for rec in ply_blt:
            bx, by, vx, vy, _ = rec
            for k in range(1, LOOK + 1):
                t = TICK * k
                qx = bx + vx * t
                qy = by + vy * t
                if qx < -20 or qy < -20 or qx > W + 20 or qy > H + 20:
                    break
                if _seg_hit(bx, by, qx, qy, walls):
                    break
                dd = math.hypot(px - qx, py - qy)
                if dd < BLT_R:
                    c += 7000.0 / k
                elif dd < BLT_SOFT:
                    c += 700.0 * (BLT_SOFT - dd) / BLT_SOFT / k
        return c

    def score(code):
        ux, uy = UNIT[code]
        px = mx + ux * STEP
        py = my + uy * STEP
        if _blocked_now(px, py, walls, W, H):
            return -1e7
        s = -bullet_cost(px, py)
        nwall = 0
        for (wx, wy, ww, wh) in walls:
            cx = wx if px < wx else (wx + ww if px > wx + ww else px)
            cy = wy if py < wy else (wy + wh if py > wy + wh else py)
            dd = math.hypot(px - cx, py - cy)
            if dd < EDGE + 8.0:
                s -= 260.0 * (EDGE + 8.0 - dd)
            if dd < 120.0 and _seg_hit(px, py, W * 0.5, H * 0.5, walls):
                s += 40.0
        closest = 1e9
        for (_i, ex, ey, ehp, _d) in foes:
            dd = math.hypot(px - ex, py - ey)
            if dd < closest:
                closest = dd
            if dd < MINR:
                s -= 26000.0 * (MINR - dd) / MINR
            elif dd < safe:
                s -= 2600.0 * (safe - dd) / safe
            elif dd > FAR:
                s -= 260.0 * (dd - FAR) / 200.0
            if dd < 420.0 and _seg_hit(px, py, ex, ey, walls):
                s += 150.0
        for (_i, fx, fy) in forts:
            dd = math.hypot(px - fx, py - fy)
            if dd < FORT_BODY:
                s -= 8000.0 * (FORT_BODY - dd) / FORT_BODY
            elif dd < FORT_SAFE:
                s -= 1200.0 * (FORT_SAFE - dd) / (FORT_SAFE - FORT_BODY)
        now = 1e9
        for (_i, ex, ey, ehp, _d) in foes:
            d0 = math.hypot(mx - ex, my - ey)
            if d0 < now:
                now = d0
        if now < 1e8 and foes:
            s += (closest - now) * 22.0
        dc = math.hypot(px - W * 0.5, py - H * 0.5)
        if dc < 240.0:
            s -= 300.0 * (240.0 - dc) / 240.0
        if code == 'STAY':
            s -= 320.0
        return s

    best = 'STAY'
    bs = score('STAY')
    for c in CODES:
        v = score(c)
        if v > bs:
            bs = v
            best = c
    if touch:
        bx = 'STAY'
        bv = -1e9
        for c in CODES:
            ux, uy = UNIT[c]
            tx = mx + ux * STEP * 3
            ty = my + uy * STEP * 3
            if _blocked_now(tx, ty, walls, W, H, EDGE):
                continue
            dd = math.hypot(tx - W * 0.5, ty - H * 0.5)
            dc = _d3(mx, my, tx, ty)
            if dd > bv:
                bv = dd
                bx = c
        best = bx

    tgt = None
    ts = -1e18
    for (i, ex, ey, ehp, d) in foes:
        if ehp <= 0:
            continue
        lim = FINISH_R if ehp <= FINISH_HP else FIRE_R
        if d > lim:
            continue
        if _seg_hit(mx, my, ex, ey, walls):
            continue
        bearing = math.atan2(ey - my, ex - mx)
        da = abs((bearing - tac + math.pi) % (2 * math.pi) - math.pi)
        if d > MIN_FIRE_DIST and da > AIM_TOL:
            continue
        s = 1200.0 if ehp <= FINISH_HP else -ehp * 6.0
        s -= d * 0.9
        if s > ts:
            ts = s
            tgt = i

    fire = False
    tid = None
    if tgt is not None and ready:
        near = min([d for (_i, _x, _y, _h, d) in foes], default=1e9)
        thp = 999.0
        for (i, _x, _y, ehp, _d) in foes:
            if i == tgt:
                thp = ehp
                break
        rich = ammo_inf or ammo > RESERVE
        quiet = True
        for rec in fort_blt + ply_blt:
            if math.hypot(rec[0] - mx + rec[2] * 0.2, rec[1] - my + rec[3] * 0.2) < QUIET_R:
                quiet = False
                break
        if (near >= MINR or thp <= FINISH_HP) and (rich or thp <= FINISH_HP) and (quiet or thp <= FINISH_HP):
            fire = True
            tid = tgt

    return {'move': best, 'fire': bool(fire), 'target_id': tid if fire else None}
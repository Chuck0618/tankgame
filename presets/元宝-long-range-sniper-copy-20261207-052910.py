# -*- coding: utf-8 -*-
"""
Champion strategy for Chuck0618/tankgame (C++17 authoritative engine).

Engine facts this code is built around (read from arena/arena.hpp + engine.cpp):
  tick 50ms | tank 125 px/s -> 6.25 px/tick | bullet 340 px/s -> 17 px/tick
  bullet cooldown 0.55s (11 ticks) | bullet dmg 25 | max_hp 100 (4 shots)
  COLLISION damage 200 == INSTANT mutual death inside chebyshev 30 of another tank
  wall touch = 5 dmg/s + lost mobility (touching within ~17px of a rect/edge)
  ammo default 30 (finite!) | fortress: 10000hp, 3-round spread every 0.28s, wall-piercing
  server aims the bullet at the target's CURRENT centre -> we CANNOT lead shots.
  => Ranking sorts SURVIVORS first, then kills. Survival is everything;
     shots only when the target's lateral drift during flight keeps it in the 18px hitbox.
  => mock.py exec()s this module ONCE, so module globals persist across ticks:
     we keep per-enemy velocity memory for real anticipation.

Action contract: decide(state) -> {"move": N|S|E|W|NE|NW|SE|SW|STAY, "fire": bool, "target_id": str|None}
Only math & random are injected; never raise (client falls back to STAY on exception).
"""

import math

# ---- engine constants (defaults; behaviour degrades gracefully if config differs) ----
_STEP = 6.25            # tank movement per tick (px)
_BSPEED = 340.0         # bullet speed (px/s)
_HITBOX = 18.0          # bullet vs tank half-square
_THALF = 15.0           # tank collision half-size
_COLLIDE = 30.0         # chebyshev contact range -> instant death
_FORT_COLLIDE = 40.0
_DT = 0.05

# ---- tuning ----
_BULLET_DANGER = 21.0   # treat predicted bullet pass within this as lethal
_DESIRE = 165.0         # preferred spacing to the duel target
_SHREADY = 78.0         # inside this, flight time is tiny -> shoot almost always
_MAXDRIFT = 13.5        # allowed lateral drift of target during bullet flight
_RANGE_FINITE = 305.0
_RANGE_INFINITE = 430.0
_FORT_KEEP = 175.0      # stay at least this far from the fortress body
_HORIZON = 1.05         # seconds of bullet look-ahead

_DIRS = (("N", (0.0, -1.0)), ("NE", (0.7071, -0.7071)), ("E", (1.0, 0.0)),
         ("SE", (0.7071, 0.7071)), ("S", (0.0, 1.0)), ("SW", (-0.7071, 0.7071)),
         ("W", (-1.0, 0.0)), ("NW", (-0.7071, -0.7071)), ("STAY", (0.0, 0.0)))

# persistent across ticks (module executed once per client process)
_MEM = {}       # enemy_id -> (x, y, frame)
_LAST = {"dir": "STAY", "frame": -1, "target": None}


def _num(v, d=0.0):
    try:
        f = float(v)
        if f != f:      # NaN guard
            return d
        return f
    except Exception:
        return d


def _rect(w):
    """wall may arrive as dict {x,y,w,h} (engine state_for) or tuple."""
    try:
        return float(w["x"]), float(w["y"]), float(w["w"]), float(w["h"])
    except Exception:
        return float(w[0]), float(w[1]), float(w[2]), float(w[3])


def _seg_hits_rect(x1, y1, x2, y2, walls, pad=0.0):
    """True if segment (x1,y1)->(x2,y2) intersects ANY wall rect (slab test)."""
    for w in walls:
        rx, ry, rw, rh = _rect(w)
        rx -= pad; ry -= pad; rw += 2 * pad; rh += 2 * pad
        dx, dy = x2 - x1, y2 - y1
        t0, t1 = 0.0, 1.0
        ok = True
        for p, d, lo, hi in ((x1, dx, rx, rx + rw), (y1, dy, ry, ry + rh)):
            if abs(d) < 1e-9:
                if p < lo or p > hi:
                    ok = False
                    break
                continue
            ta, tb = (lo - p) / d, (hi - p) / d
            if ta > tb:
                ta, tb = tb, ta
            t0, t1 = max(t0, ta), min(t1, tb)
            if t0 > t1:
                ok = False
                break
        if ok:
            return True
    return False


def _blocked(x, y, W, H, walls, half=_THALF):
    if x - half < 0.0 or y - half < 0.0 or x + half > W or y + half > H:
        return True
    for wr in walls:
        wx, wy, ww, wh = _rect(wr)
        if x + half > wx and x - half < wx + ww and y + half > wy and y - half < wy + wh:
            return True
    return False


def _cpa(px, py, bx, by, vx, vy):
    """Closest distance the bullet (pos b, vel v px/s) ever gets to point p."""
    rx, ry = px - bx, py - by
    vv = vx * vx + vy * vy
    if vv < 1e-9:
        return math.hypot(rx, ry)
    t = -(rx * vx + ry * vy) / vv
    if t < 0.0:
        t = 0.0
    elif t > _HORIZON:
        t = _HORIZON
    return math.hypot(rx + vx * t, ry + vy * t)


def decide(state):
    try:
        return _decide(state)
    except Exception:
        return {"move": "STAY", "fire": False, "target_id": None}


def _decide(state):
    me = state.get("me") or {}
    if not me.get("alive", True):
        return {"move": "STAY", "fire": False, "target_id": None}

    W = _num(state.get("map_width"), 960.0) or 960.0
    H = _num(state.get("map_height"), 600.0) or 600.0
    frame = state.get("frame_id", 0)
    try:
        frame = int(frame)
    except Exception:
        frame = 0

    # new match -> drop stale memory
    if frame < _LAST["frame"] - 2:
        _MEM.clear()
    _LAST["frame"] = frame

    mx, my = _num(me.get("x"), W / 2), _num(me.get("y"), H / 2)
    hp = _num(me.get("hp"), 100.0)
    maxhp = _num(me.get("max_hp"), 100.0) or 100.0
    ready = me.get("cooldown_ready") is True
    ammo = me.get("ammo")
    infinite = me.get("ammo_infinite") is True or ammo is None
    if not infinite:
        try:
            ammo = int(ammo)
        except Exception:
            ammo, infinite = 0, True
    wall_hurt = me.get("wall_touching") is True
    my_id = me.get("id")

    walls = []
    for w in (state.get("walls") or []):
        try:
            walls.append(_rect(w))
        except Exception:
            pass

    # ---------------- enemies ----------------
    foes, forts = [], []
    for e in (state.get("enemies") or []):
        if not e.get("alive", True):
            continue
        ex, ey = _num(e.get("x")), _num(e.get("y"))
        if e.get("fortress") is True:
            forts.append((ex, ey))
            continue
        eid = e.get("id")
        pv = _MEM.get(eid)
        vx, vy = 0.0, 0.0
        if pv and frame > pv[2]:
            dt = max(_DT, (frame - pv[2]) * _DT)
            vx, vy = (ex - pv[0]) / dt, (ey - pv[1]) / dt
            # ignore absurd teleport jumps
            if math.hypot(vx, vy) > 140.0:
                vx, vy = 0.0, 0.0
        _MEM[eid] = (ex, ey, frame)
        foes.append({"id": eid, "x": ex, "y": ey,
                     "hp": _num(e.get("hp"), maxhp), "maxhp": _num(e.get("max_hp"), maxhp) or maxhp,
                     "kills": _num(e.get("kills")), "vx": vx, "vy": vy,
                     "dist": math.hypot(ex - mx, ey - my)})

    # prune memory of the dead/gone
    if len(_MEM) > 24:
        alive_ids = {f["id"] for f in foes}
        for k in [k for k in _MEM if k not in alive_ids]:
            _MEM.pop(k, None)

    # ---------------- bullets ----------------
    bullets = []
    for b in (state.get("bullets") or []):
        if b.get("owner_id") == my_id:
            continue
        bx, by = _num(b.get("x")), _num(b.get("y"))
        bvx, bvy = _num(b.get("vx")), _num(b.get("vy"))
        if abs(bvx) < 1e-6 and abs(bvy) < 1e-6:
            continue
        # a normal bullet already wall-separated from us can never arrive
        if b.get("ignore_walls") is not True and _seg_hits_rect(bx, by, mx, my, walls) \
                and math.hypot(bx - mx, by - my) > 60.0:
            continue
        bullets.append((bx, by, bvx, bvy))

    # ---------------- target choice ----------------
    tgt, tgt_info = None, None
    if foes:
        best = None
        for f in foes:
            d = f["dist"]
            if d < 1e-3:
                d = 1e-3
            ax, ay = (f["x"] - mx) / d, (f["y"] - my) / d
            tof = d / _BSPEED
            # lateral drift of the foe during bullet flight (what breaks our un-leadable shot)
            perp = abs(f["vx"] * ay - f["vy"] * ax)
            drift = perp * tof
            radial = f["vx"] * ax + f["vy"] * ay      # <0 => closing on us (easy hit)
            muzzle_x, muzzle_y = mx + ax * 22.0, my + ay * 22.0
            los = not _seg_hits_rect(muzzle_x, muzzle_y, f["x"], f["y"], walls)
            # finishable: one shot kills
            lethal = f["hp"] <= 25.0   # default bullet_damage 25 -> one shot finishes
            score = 0.0
            if los:
                score += 6.0
            if drift <= _MAXDRIFT:
                score += 10.0 - min(10.0, drift / _MAXDRIFT * 10.0)
            if radial < 0:
                score += min(4.0, -radial / 30.0)          # reward chargers (free kills)
            if lethal:
                score += 7.0 * (1.0 + f["kills"] * 0.3)     # steal the finish
            score -= abs(d - _DESIRE) / _DESIRE * 3.0       # keep a duelling range
            score -= (f["hp"] / f["maxhp"]) * 1.0           # soften up the wounded
            f["_score"] = score
            f["_drift"], f["_los"], f["_tof"] = drift, los, tof
            if best is None or score > best["_score"]:
                best = f
        tgt = best
        tgt_info = best

    range_cap = _RANGE_INFINITE if infinite else _RANGE_FINITE
    fire = False
    target_id = tgt["id"] if tgt else None
    if tgt is not None and ready and (infinite or ammo > 0):
        d = max(tgt["dist"], 1e-3)
        if tgt["_los"] and d <= range_cap and (tgt["_drift"] <= _MAXDRIFT or d <= _SHREADY):
            # finite ammo: never flame a hopeless long-range lateral shot
            if infinite or (tgt["_drift"] <= _MAXDRIFT and d <= _RANGE_FINITE):
                fire = True

    # ---------------- fortress repulsion ----------------
    def fort_pen(x, y):
        p = 0.0
        for fx, fy in forts:
            fd = math.hypot(x - fx, y - fy)
            if fd < _FORT_KEEP:
                p += (_FORT_KEEP - fd) / _FORT_KEEP * 80.0
            if fd < _FORT_COLLIDE + 8.0:
                p += 200.0
        return p

    # ---------------- candidate move ----------------
    cx, cy = W / 2.0, H / 2.0
    best_dir, best_cost, best_fallback = "STAY", 1e18, ("STAY", 1e18)
    tpos = (tgt["x"], tgt["y"]) if tgt else (cx, cy)

    for name, (ux, uy) in _DIRS:
        nx, ny = mx + ux * _STEP, my + uy * _STEP
        hard = False
        mincpa = 1e9
        for (bx, by, bvx, bvy) in bullets:
            c = _cpa(nx, ny, bx, by, bvx, bvy)
            if c < mincpa:
                mincpa = c
            if c < _BULLET_DANGER:
                hard = True
                break
        if not hard:
            # instant-death contact avoidance (chebyshev boxes)
            for f in foes:
                if abs(nx - f["x"]) < _COLLIDE + 3.0 and abs(ny - f["y"]) < _COLLIDE + 3.0:
                    hard = True
                    break
        if not hard:
            for fx, fy in forts:
                if math.hypot(nx - fx, ny - fy) < _FORT_COLLIDE + 10.0:
                    hard = True
                    break
        if not hard and _blocked(nx, ny, W, H, walls):
            hard = True

        # ---- cost ----
        cost = 0.0
        cost += fort_pen(nx, ny)
        # nearest living foe: keep personal space (their bullets + contact)
        nd = 1e9
        for f in foes:
            nd = min(nd, math.hypot(nx - f["x"], ny - f["y"]))
        if nd < 130.0:
            cost += (130.0 - nd) / 130.0 * 26.0
        # duelling range to target
        if tgt is not None:
            td = math.hypot(nx - tpos[0], ny - tpos[1])
            cost += abs(td - _DESIRE) / _DESIRE * 7.0
            mz_x, mz_y = nx + (tpos[0] - nx) / max(td, 1e-3) * 22.0, ny + (tpos[1] - ny) / max(td, 1e-3) * 22.0
            if not _seg_hits_rect(mz_x, mz_y, tpos[0], tpos[1], walls):
                cost -= 3.5
        # bullet clearance (soft, on top of the hard cut)
        if mincpa < 1e8:
            cost += max(0.0, (34.0 - min(mincpa, 34.0))) * 0.9
        # wall / edge discomfort
        edge = min(nx - _THALF, ny - _THALF, W - _THALF - nx, H - _THALF - ny)
        if edge < 26.0:
            cost += (26.0 - edge) * 1.6
        if wall_hurt and name != "STAY":
            cost -= 0.0
        # centre bias so we never get corralled into a corner
        cost += 4.0 * ((abs(nx - cx) / cx) ** 2 + (abs(ny - cy) / cy) ** 2)
        # panic: low hp -> value distance from everyone even more
        if hp / maxhp < 0.45:
            cost -= min(nd, 300.0) / 300.0 * 6.0
        # hysteresis / anti-jitter
        if name == _LAST["dir"]:
            cost -= 2.2
        if name == "STAY":
            cost -= 1.4

        if hard:
            esc = mincpa if mincpa < 1e8 else -1.0
            # fallback ranking: prefer max bullet clearance, then same cost shape
            fb = cost + (1000.0 - min(mincpa, 1000.0)) if mincpa < 1e8 else cost + 5000.0
            if fb < best_fallback[1]:
                best_fallback = (name, fb)
            continue
        if cost < best_cost:
            best_cost, best_dir = cost, name

    if best_dir == "STAY" and best_cost >= 1e17:
        best_dir = best_fallback[0]

    # If standing still is lethal but we had no legal escape, still hand back something.
    _LAST["dir"] = best_dir
    if tgt is not None:
        _LAST["target"] = target_id
    return {"move": best_dir, "fire": fire, "target_id": target_id}

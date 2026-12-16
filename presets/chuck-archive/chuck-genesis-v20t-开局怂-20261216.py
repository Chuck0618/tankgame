# chuck-genesis v19 -- 自研架构底盘: 威胁回避导航 + 机会主义开火 + 排位意识
# 情报来源: 引擎实测(判定盒18/弹速340/CD0.55/墙伤5/s/击退0.12s/速度125), 阿满与GLM公开策略机制级逆向,
# 以及本方16轮A/B定论: 不追猎、不放水降门槛、不抢交火、不猎领跑者; 存活是入场券, (kills,hp)元组定奖金.
import math

SQ = 0.7071
MV = (("STAY", 0.0, 0.0), ("N", 0.0, -1.0), ("NE", SQ, -SQ), ("E", 1.0, 0.0),
      ("SE", SQ, SQ), ("S", 0.0, 1.0), ("SW", -SQ, SQ), ("W", -1.0, 0.0), ("NW", -SQ, -SQ))
VD = {n: (ux, uy) for n, ux, uy in MV}
REV = {"STAY": "STAY", "N": "S", "S": "N", "E": "W", "W": "E",
       "NE": "SW", "SW": "NE", "NW": "SE", "SE": "NW"}
M = {"f": -1, "left": 99.0, "dt": 0.025, "prev": {}, "gv": {}, "dry": {}, "ph": {},
     "pend": None, "move": "STAY", "act": None, "hp": {}, "shots": 0, "stay_n": 0, "lx": -99.0, "ly": -99.0, "focus": None}


def _seg(x1, y1, dx, dy, w):
    wx, wy, ww, wh = w["x"], w["y"], w["w"], w["h"]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - wx), (dx, wx + ww - x1), (-dy, y1 - wy), (dy, wy + wh - y1)):
        if -1e-9 < p < 1e-9:
            if q < 0.0:
                return 2.0, 0.0
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return 2.0, 0.0
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return 2.0, 0.0
                if r < t1:
                    t1 = r
    return t0, t1


def _los(x1, y1, x2, y2, walls):
    dx, dy = x2 - x1, y2 - y1
    for w in walls:
        t0, t1 = _seg(x1, y1, dx, dy, w)
        if t0 < t1 - 1e-9:
            return False
    return True


def _wallt(bx, by, vx, vy, walls):
    best = 2.4
    for w in walls:
        t0, t1 = _seg(bx, by, vx * 2.4, vy * 2.4, w)
        if t0 < t1 and 0.0 <= t0 * 2.4 < best:
            best = t0 * 2.4
    return best


def _fits(x, y, walls, mw, mh, pad=16.0):
    if x < pad or y < pad or x > mw - pad or y > mh - pad:
        return False
    for w in walls:
        if w["x"] - pad < x < w["x"] + w["w"] + pad and w["y"] - pad < y < w["y"] + w["h"] + pad:
            return False
    return True


def _quality(e, x, y, vx, vy, bs):
    dx, dy = e["x"] - x, e["y"] - y
    d = max(1.0, math.hypot(dx, dy))
    ux, uy = dx / d, dy / d
    flight = max(0.0, d - 22.0) / max(60.0, bs - vx * ux - vy * uy)
    miss = abs(vx * uy - vy * ux) * flight
    q = (1.0 / (1.0 + ((miss - 10.0) / 13.0) ** 2)) / (1.0 + 0.5 * flight * flight)
    if e.get("idle_seconds", 0.0) > 0.45 and d < 240.0:
        q = max(q, 0.90)
    if e.get("wall_touching"):
        q = max(q, 0.66)
    if not e.get("cooldown_ready", True):
        q = min(1.0, q + 0.10)
    return q, d


def decide(state):
    me = state["me"]
    frame = int(state.get("frame_id", 0))
    if frame == M["f"] and M["act"] is not None:
        return dict(M["act"])
    left = float(state.get("time_left", 0.0))
    x, y = float(me["x"]), float(me["y"])
    walls = state.get("walls", ())
    mw, mh = float(state.get("map_width", 960.0)), float(state.get("map_height", 600.0))
    bs = 340.0
    # ---- 计时 / 速度估计 / 上枪回执(dry) ----
    if M["f"] >= 0 and frame > M["f"]:
        df = frame - M["f"]
        dl = M["left"] - left
        if 0.004 <= dl / df <= 0.2:
            M["dt"] = dl / df
    if M["pend"] is not None:
        h0, h1 = M["ph"].get(M["pend"]), M["hp"].get(M["pend"])
        if h0 is not None and h1 is not None and h0 > h1:
            M["dry"][M["pend"]] = 0
        M["pend"] = None
    if "lx" in M:
        dsp = math.hypot(x - M["lx"], y - M["ly"])
        if dsp < 3.2:
            M["stay_n"] += 1
        elif dsp > 4.5:
            M["stay_n"] = 0
    M["lx"], M["ly"] = x, y
    M["left"], M["f"] = left, frame
    speed = 125.0
    vel = {}
    for t in state["enemies"]:
        q = M["prev"].get(t["id"])
        ax, ay = VD.get(t.get("last_action"), (0.0, 0.0))
        if q is not None and M["dt"] > 0:
            vx, vy = (t["x"] - q[0]) / M["dt"], (t["y"] - q[1]) / M["dt"]
            if vx * vx + vy * vy > (1.4 * speed) ** 2 or vx * vx + vy * vy < 400.0:
                vx, vy = ax * speed, ay * speed
        else:
            vx, vy = ax * speed, ay * speed
        vel[t["id"]] = (vx, vy)
    foes = [e for e in state["enemies"] if e.get("alive") and not e.get("fortress")]
    ghz = []
    for g in state["enemies"]:
        if g.get("ghost") and g.get("phase") in ("solid", "fade_in") \
                and _los(x, y, g["x"], g["y"], walls):
            gvx, gvy = M["gv"].get(g["id"], (0.0, 0.0))
            if gvx * gvx + gvy * gvy > 4096.0:
                gvx, gvy = 0.0, 0.0
            arm = 0.0 if g["phase"] == "solid" else max(0.0, float(g.get("phase_left", 1.5)))
            ghz.append((g["x"], g["y"], gvx, gvy, arm))
    fort = next((e for e in state["enemies"] if e.get("fortress") and not e.get("ghost")), None)
    obs = list(walls)
    if fort is not None:
        obs.append({"x": fort["x"] - 24.0, "y": fort["y"] - 24.0, "w": 48.0, "h": 48.0})
    if fort is not None:
        f2x, f2y = fort["x"], fort["y"]
    else:
        f2x = f2y = -9999.0
    # ---- 移动: 9向前瞻(子弹扫掠+幽灵推离+枪线暴露+距离带), 排位定距离带 ----
    lead = max([(e.get("kills", 0), e.get("hp", 0)) for e in foes], default=(-1, -1))
    win = (me.get("kills", 0), me.get("hp", 0)) >= lead
    band = 190.0 if win else 170.0
    SCORE = {}
    bullets = [(b["x"], b["y"], b["vx"], b["vy"],
                _wallt(b["x"], b["y"], b["vx"], b["vy"], walls))
               for b in state.get("bullets", ()) if b.get("owner_id") != me.get("id")]
    best_mv, best_sc = "STAY", 1e18
    for name, ux, uy in MV:
        pen, px, py, blocked = 0.0, x, y, False
        for i in range(1, 11):
            t = i * 0.085
            px, py = x + ux * speed * t, y + uy * speed * t
            if not _fits(px, py, walls, mw, mh):
                pen += 60.0 / i
                blocked = True
                break
            for bx, by, bvx, bvy, bt in bullets:
                if bt < t:
                    continue
                if abs(bx + bvx * t - px) < 21.0 and abs(by + bvy * t - py) < 21.0:
                    pen += 55.0 - 4.5 * i
            for gx0, gy0, gvx, gvy, arm in ghz:
                lt = t + arm
                if lt > 1.7:
                    continue
                cd = max(abs(gx0 + gvx * lt - px), abs(gy0 + gvy * lt - py))
                if cd < 95.0:
                    pen += (95.0 - cd) * (1.1 + 0.28 * i)
                elif cd < 210.0:
                    pen += (210.0 - cd) * (0.10 + 0.05 * i)
        if blocked:
            px, py = x, y
        ex, mind, seen_n = 0.0, 1e9, 0
        for e in foes:
            d = math.hypot(e["x"] - px, e["y"] - py)
            if d < mind:
                mind = d
            if d < 345.0 and _los(px, py, e["x"], e["y"], obs):
                seen_n += 1
                f = max(0.0, 1.0 - math.hypot(e["x"] - x, e["y"] - y) / 345.0)
                soft = not e.get("cooldown_ready", True) or e.get("idle_seconds", 0) > 0.3
                ex += f * (1.2 if soft else 2.4)
                if not soft:
                    rx, ry = (px - e["x"]) / d, (py - e["y"]) / d
                    rad = ux * rx + uy * ry
                    if name == "STAY":
                        ex += f * 3.0
                    elif rad < -0.55:
                        ex += f * (7.5 if frame < 150 else 3.0)
                    elif rad > 0.55 and d < 260.0:
                        ex -= f * (3.2 if frame < 150 else 1.5)
        if seen_n >= 2:
            ex *= 1.15
        if fort is not None:
            fdm = math.hypot(fort["x"] - px, fort["y"] - py)
            if fdm < 330.0 and _los(px, py, fort["x"], fort["y"], walls):
                ex += max(0.0, 1.0 - fdm / 330.0) * (1.5 if fort.get("aim_target_id") == me.get("id") else 0.45)
        sc = pen + ex * 27.0 - (1.0 if name == M["move"] else 0.0)
        if name == "STAY":
            sc += 6.0 + max(0.0, 4.0 * (M["stay_n"] - 1))
        if M["move"] != "STAY" and name == REV[M["move"]]:
            sc += 6.0
        if name != "STAY":
            edge = min(px, py, mw - px, mh - py)
            if 40.0 <= edge <= 115.0:
                sc -= 7.0
            elif edge < 40.0:
                sc += (40.0 - edge) * 0.35
            else:
                sc += min(9.0, (edge - 115.0) * 0.08)
            openv = 0
            for _, qx, qy in MV[1:]:
                if _fits(px + qx * 60.0, py + qy * 60.0, walls, mw, mh, 16.0):
                    openv += 1
            sc -= 1.6 * openv
        if mind < 1e9 and mind < band:
            sc += (band - mind) * (0.06 if not win else 0.03)
        if name != "STAY":
            free = 0
            for _, qx, qy in MV[1:]:
                if _fits(px + qx * 32.0, py + qy * 32.0, walls, mw, mh, 16.0):
                    free += 1
            if free < 3:
                sc += 18.0
            elif free < 5:
                sc += 6.0
        SCORE[name] = sc
        if sc < best_sc:
            best_sc, best_mv = sc, name
    if M["stay_n"] >= 12:
        esc = []
        for name, ux, uy in MV:
            if name == "STAY":
                continue
            reach = 0
            for tt in (0.16, 0.32, 0.48, 0.64):
                if _fits(x + ux * speed * tt, y + uy * speed * tt, walls, mw, mh):
                    reach += 1
            free = 0
            for _, qx, qy in MV[1:]:
                if _fits(x + qx * 40.0, y + qy * 40.0, walls, mw, mh):
                    free += 1
            esc.append((-reach, SCORE.get(name, 0.0), name))
        esc.sort()
        best_mv = "STAY"
        for _, _, nm in esc:
            ex1, ey1 = VD[nm]
            if _fits(x + ex1 * 5.0, y + ey1 * 5.0, walls, mw, mh, 15.0):
                best_mv = nm
                break
    if frame < 110 and min(x, y, mw - x, mh - y) > 150.0 and \
            min([math.hypot(e["x"] - x, e["y"] - y) for e in foes] or [999.0]) > 220.0:
        ed = min(x, y, mw - x, mh - y)
        best_mv = "W" if ed == x else ("N" if ed == y else ("E" if ed == mw - x else "S"))
    ax, ay = VD[best_mv]
    if not _fits(x + ax * 5.0, y + ay * 5.0, walls, mw, mh, 15.0):
        best_mv = "STAY"
    # ---- 开火: 机会主义四道门(质量/节弹/防空转/视线) + E1计数平权 + 堡垒残血截胡 ----
    inf = bool(me.get("ammo_infinite")) or me.get("ammo") is None
    ammo = 999 if inf else int(me.get("ammo", 0))
    reserve = 0
    shots = me.get("shots_fired", 0)
    fire_id = None
    if ammo > 0 and me.get("cooldown_ready"):
        best = None
        for e in foes:
            vx, vy = vel.get(e["id"], (0.0, 0.0))
            q, d = _quality(e, x, y, vx, vy, bs)
            hp = e.get("hp", 80)
            thr = 0.0 if d < 470.0 else 99.0
            if hp <= 50:
                thr = min(thr, 0.22)
            if hp <= 25:
                thr = min(thr, 0.18 if d < 180.0 else 0.26)
            if d < 170.0:
                thr = min(thr, 0.12)
            if hp <= 50 and d < 240.0:
                thr = min(thr, 0.08)
            if left < 9:
                thr -= 0.06
            if left > 86.0:
                thr -= 0.05
            if e["id"] == M["focus"] and d < 240.0 and hp < 70:
                thr -= 0.04
            if M["dry"].get(e["id"], 0) >= 5 and hp > 25 and d > 200.0:
                M["dry"][e["id"]] = 0
                continue
            if not inf and ammo <= reserve and hp > 25:
                continue
            if q < thr:
                continue
            sx, sy = x + 22.0 * (e["x"] - x) / d, y + 22.0 * (e["y"] - y) / d
            if not _los(sx, sy, e["x"], e["y"], obs):
                continue
            if fort is not None:
                px1, py1 = e["x"] - sx, e["y"] - sy
                pl = max(1.0, math.hypot(px1, py1))
                tpar = ((f2x - sx) * px1 + (f2y - sy) * py1) / (pl * pl)
                if tpar > 0.0:
                    perp = abs((f2x - sx) * (py1 / pl) - (f2y - sy) * (px1 / pl))
                    if perp < 30.0 and tpar * pl > pl - 10.0:
                        continue
            sc = q * (1.0 + 60.0 / max(14.0, hp)) * (1.15 if d < 200.0 else 1.0) \
                * (1.3 if hp < e.get("max_hp", 80) * 0.75 else 1.0) \
                * (1.6 if e["id"] == M["focus"] and hp < 70 else 0.72 if M["focus"] is not None
                   and hp < 70 and e["id"] != M["focus"] else 1.0)
            if best is None or sc > best[0]:
                best = (sc, e["id"])
        if best is not None:
            fire_id = best[1]
            M["focus"] = fire_id
    if M["focus"] is not None and all(e["id"] != M["focus"] for e in foes):
        M["focus"] = None
    aman = next((e for e in foes if str(e.get("name", "")).strip() in ("阿满", "aman", "Aman")), None)
    if fire_id is None and me.get("cooldown_ready") and aman is not None and shots < aman.get("shots_fired", 0) \
            and (inf or ammo > max(35, reserve + 25)) and foes:
        cand = sorted(foes, key=lambda e: (e["x"] - x) ** 2 + (e["y"] - y) ** 2, reverse=True)
        for e in cand:
            dd = max(1.0, math.hypot(e["x"] - x, e["y"] - y))
            if _los(x + 22.0 * (e["x"] - x) / dd, y + 22.0 * (e["y"] - y) / dd, e["x"], e["y"], obs):
                fire_id = e["id"]
                break
    if fire_id is None and fort is not None and fort.get("hp", 999) <= 100 \
            and (inf or ammo > reserve + 15) and me.get("cooldown_ready"):
        fd = max(1.0, math.hypot(fort["x"] - x, fort["y"] - y))
        if _los(x + 22.0 * (fort["x"] - x) / fd, y + 22.0 * (fort["y"] - y) / fd,
                fort["x"], fort["y"], walls):
            fire_id = fort["id"]
    if fire_id is not None:
        M["pend"] = fire_id
        M["ph"] = {e["id"]: e.get("hp", 0) for e in foes}
        M["dry"][fire_id] = M["dry"].get(fire_id, 0) + 1
    M["shots"] = shots
    act = {"move": best_mv, "fire": fire_id is not None, "target_id": fire_id}
    M["move"], M["act"] = best_mv, act
    M["prev"] = {e["id"]: (e["x"], e["y"]) for e in state["enemies"]}
    M["prev"].update({g["id"]: (g["x"], g["y"]) for g in state.get("ghosts", ())})
    M["hp"] = {e["id"]: e.get("hp", 0) for e in state["enemies"]}
    for g in state.get("ghosts", ()):
        q = M["gv"].get(g["id"])
        M["gv"][g["id"]] = ((g["x"] - q[0]) / M["dt"], (g["y"] - q[1]) / M["dt"]) \
            if q is not None and M["dt"] > 0 else (0.0, 0.0)
    return dict(act)

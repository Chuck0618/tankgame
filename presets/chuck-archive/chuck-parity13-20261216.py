
import heapq
import math


DIAGONAL = math.sqrt(0.5)
MOVES = (
    ("STAY", 0, 0), ("N", 0, -1), ("NE", DIAGONAL, -DIAGONAL),
    ("E", 1, 0), ("SE", DIAGONAL, DIAGONAL), ("S", 0, 1),
    ("SW", -DIAGONAL, DIAGONAL), ("W", -1, 0), ("NW", -DIAGONAL, -DIAGONAL),
)
VECTORS = {name: (vx, vy) for name, vx, vy in MOVES}
IDLE = {"move": "STAY", "fire": False, "target_id": None}
MEM = {}
HORIZON = 0.84
HUGE = 1e12


def _ray(x, y, vx, vy, box, end):
    """First time a moving point enters a closed rectangle."""
    left, top, right, bottom = box
    lo, hi = 0.0, end
    if vx:
        a, b = (left - x) / vx, (right - x) / vx
        if a > b:
            a, b = b, a
        lo, hi = max(lo, a), min(hi, b)
    elif x < left or x > right:
        return HUGE
    if vy:
        a, b = (top - y) / vy, (bottom - y) / vy
        if a > b:
            a, b = b, a
        lo, hi = max(lo, a), min(hi, b)
    elif y < top or y > bottom:
        return HUGE
    return lo if lo <= hi else HUGE


def _visible(x, y, gx, gy, boxes):
    return all(_ray(x, y, gx - x, gy - y, box, 1) > 1 for box in boxes)


def _inflate(box, pad):
    a, b, c, d = box
    return a - pad, b - pad, c + pad, d + pad


def _fits(x, y, boxes, width, height):
    return (15 <= x <= width - 15 and 15 <= y <= height - 15 and
            not any(a < x < c and b < y < d for a, b, c, d in boxes))


def _slide(x, y, dx, dy, boxes, width, height):
    a, b = x + dx, y + dy
    if _fits(a, b, boxes, width, height):
        return a, b
    if dx and _fits(a, y, boxes, width, height):
        return a, y
    if dy and _fits(x, b, boxes, width, height):
        return x, b
    return x, y


def _clearance(x, y, walls, width, height):
    gap = min(x, y, width - x, height - y)
    for a, b, c, d in walls:
        gap = min(gap, max(a - x, x - c, b - y, y - d))
    return gap


def _waypoint(x, y, gx, gy, walls, width, height):
    if _visible(x, y, gx, gy, walls):
        return gx, gy
    if "corners" not in MEM:
        points = []
        for a, b, c, d in walls:
            for px, py in ((a-2,b-2), (a-2,d+2), (c+2,b-2), (c+2,d+2)):
                if _fits(px, py, walls, width, height):
                    points.append((px, py))
        edges = [[] for _ in points]
        for i, (px, py) in enumerate(points):
            for j in range(i):
                ax, ay = points[j]
                if _visible(px, py, ax, ay, walls):
                    length = math.hypot(px-ax, py-ay)
                    edges[i].append((j, length))
                    edges[j].append((i, length))
        MEM["corners"] = points, edges
    points, edges = MEM["corners"]
    distances, queue = [HUGE] * len(points), []
    for i, (px, py) in enumerate(points):
        if _visible(px, py, gx, gy, walls):
            distances[i] = math.hypot(px - gx, py - gy)
            heapq.heappush(queue, (distances[i], i))
    while queue:
        dist, i = heapq.heappop(queue)
        if dist != distances[i]:
            continue
        for j, length in edges[i]:
            if dist + length < distances[j]:
                distances[j] = dist + length
                heapq.heappush(queue, (distances[j], j))
    options = [(distances[i] + math.hypot(px-x, py-y), px, py)
               for i, (px, py) in enumerate(points)
               if distances[i] < HUGE and _visible(x, y, px, py, walls)]
    return min(options)[1:] if options else (gx, gy)


def _motion(tank, prior, elapsed, speed):
    ux, uy = VECTORS.get(tank.get("last_action"), (0., 0.))
    if prior is None or not 0.002 < elapsed <= 0.25:
        return ux * speed, uy * speed
    vx, vy = (tank["x"] - prior[0]) / elapsed, (tank["y"] - prior[1]) / elapsed
    if vx * vx + vy * vy > (speed * 1.30) ** 2:
        return ux * speed, uy * speed
    return vx, vy


def _ghost_tracks(state, previous, elapsed, x, y, speed):
    entries = state.get("ghosts")
    if entries is None:
        hazards = state.get("hazards") or ()
        entries = hazards.get("ghosts", ()) if isinstance(hazards, dict) else hazards
        if not entries and state.get("ghost"):
            entries = [state["ghost"]]
    active, seen = [], {}
    for ghost in (entries or ())[:10]:
        if not isinstance(ghost, dict) or not ghost.get("enabled", True):
            continue
        phase = ghost.get("phase", "")
        if phase not in ("fade_in", "solid"):
            continue
        gx, gy = ghost["x"], ghost["y"]
        ident = ghost.get("id")
        seen[ident] = (gx, gy)
        remaining = float(ghost.get("phase_left", HORIZON))
        start = remaining if phase == "fade_in" else 0.
        stop = min(remaining, HORIZON) if phase == "solid" else HORIZON
        if start > stop:
            continue
        radius = float(ghost.get("collision_range", 32))
        drift = float(ghost.get("speed", 45))
        if math.hypot(gx-x, gy-y) > radius + (speed + drift) * HORIZON + 30:
            continue
        vx, vy = ghost.get("vx", 0), ghost.get("vy", 0)
        if ident in previous and 0.002 < elapsed <= 0.25:
            ox, oy = previous[ident]
            ax, ay = (gx - ox) / elapsed, (gy - oy) / elapsed
            if math.hypot(ax, ay) <= drift * 1.3 + 1:
                vx, vy = ax, ay
        active.append((gx, gy, vx, vy, start, stop, radius + 3, 7.0))
    return active, seen


def _bullets(state, x, y, ident, speed, boxes, width, height):
    threats = []
    for b in state.get("bullets", ()):
        if b.get("owner_id") == ident:
            continue
        bx, by, vx, vy = b["x"], b["y"], b["vx"], b["vy"]
        v2 = vx * vx + vy * vy
        if v2 < 1:
            continue
        rx, ry = x - bx, y - by
        at = max(0., min(HORIZON, (rx * vx + ry * vy) / v2))
        miss = math.hypot(rx - vx * at, ry - vy * at)
        if miss > 28 + speed * HORIZON:
            continue
        stop = HORIZON
        if vx:
            stop = min(stop, ((width if vx > 0 else 0) - bx) / vx)
        if vy:
            stop = min(stop, ((height if vy > 0 else 0) - by) / vy)
        if not b.get("ignore_walls") and b.get("owner_id") != "FORT":
            for box in boxes:
                stop = min(stop, _ray(bx, by, vx, vy, box, stop))
        if stop > 0:
            threats.append((at + miss / 230., (bx, by, vx, vy, 0., stop, 18.7, 2.3)))
    threats.sort(key=lambda pair: pair[0])
    return [v for _, v in threats[:16]]


def _sweep(path, hazard):
    """Contact and clearance penalties on the moving parts of one candidate path."""
    gx, gy, vx, vy, start, stop, r, weight = hazard
    hitbox = (-r, -r, r, r)
    penalty = 0.
    for t, end, x, y, tx, ty in path:
        a, b = max(start, t), min(stop, end)
        if a >= b:
            continue
        rx = x + tx * (a-t) - gx - vx*a
        ry = y + ty * (a-t) - gy - vy*a
        dx, dy = tx-vx, ty-vy
        duration = b-a
        if abs(rx) > r+17+abs(dx)*duration or abs(ry) > r+17+abs(dy)*duration:
            continue
        contact = _ray(rx, ry, dx, dy, hitbox, duration)
        if contact <= duration:
            soon = a + contact
            lethal = 4. if weight >= 7 and soon <= .36 else 1.
            return lethal * weight * 1850. / (0.20 + soon)
        v2 = dx*dx + dy*dy
        tau = max(0., min(duration, -(rx*dx + ry*dy) / v2)) if v2 else 0.
        gap = max(abs(rx+dx*tau), abs(ry+dy*tau)) - r
        penalty = max(penalty, max(0., 13.-gap) * weight * 2. / (0.5 + a + tau))
    return penalty


def _near_rounds(rounds, x, y, speed, window):
    nearby = []
    for bx, by, vx, vy, _, stop, radius, _ in rounds:
        end = min(window, stop)
        rx, ry = x-bx, y-by
        t = max(0., min(end, (rx*vx+ry*vy)/(vx*vx+vy*vy)))
        if math.hypot(rx-vx*t, ry-vy*t) <= speed*window + 1.42*radius + 2:
            nearby.append((bx, by, vx, vy, end))
    return nearby


def _incoming_cost(x, y, ax, ay, speed, dt, count, rounds, boxes, width, height):
    """Resolve the first few ticks in engine order for already airborne rounds."""
    if not rounds:
        return 0.
    positions = []
    for i in range(count):
        x, y = _slide(x, y, ax*speed*dt, ay*speed*dt, boxes, width, height)
        positions.append((i*dt, x, y))
    score = 0.
    for bx, by, vx, vy, end in rounds:
        for t, px, py in positions:
            span = min(dt, end-t)
            if span <= 0:
                break
            rx, ry = bx + vx*t-px, by + vy*t-py
            if abs(rx) > 18+abs(vx)*span or abs(ry) > 18+abs(vy)*span:
                continue
            contact = _ray(rx, ry, vx, vy, (-18., -18., 18., 18.), span)
            if contact <= span:
                score += 15000. / (.28 + t + contact)
                break
    return score


def _volleys(me, enemies, left):
    records = MEM.setdefault("volleys", {})
    shots = me.get("shots_fired", 0)
    fired_at = MEM.get("last", IDLE)["target_id"] if shots > MEM.get("shots", shots) else None
    for e in enemies:
        hp = e.get("hp", 80)
        row = records.setdefault(e["id"], [hp, 0, left+10])
        if fired_at == e["id"]:
            row[1] += 1
            row[2] = MEM["last_shot"] = left
        if hp < row[0]:
            row[1] = 0
        row[0] = hp
    MEM["shots"] = shots
    return records


def _shot(x, y, e, evx, evy, muzzle_speed, boxes, ammo, left):
    rx, ry = e["x"]-x, e["y"]-y
    dist = max(1., math.hypot(rx, ry))
    hp, dry, last = MEM["volleys"][e["id"]]
    if dist > 135 and hp > 25 and left > 7:
        if dry >= 4 and last-left < min(4., 1.6 + dry*.22):
            return 0.
        if ammo < .70*left and MEM.get("last_shot", left+10)-left < 1.5:
            return 0.
    ux, uy = rx/dist, ry/dist
    sx, sy = x + 22*ux, y + 22*uy
    if not _visible(sx, sy, e["x"], e["y"], boxes):
        return 0.
    flight = max(0., dist-22) / max(40., muzzle_speed - evx*ux - evy*uy)
    miss = abs(evx*uy-evy*ux) * flight
    chance = (1. / (1. + (max(0., miss-13.)/22.)**2)) / (1. + 0.62*flight*flight)
    threshold = 0.44 if ammo >= .72*left else 0.56
    if left<9 or e.get("hp",80)<=40 or e.get("idle_seconds") or not e.get("cooldown_ready"):
        threshold -= 0.14
    if ammo < 6 and left > 8:
        threshold = 0.62
    if chance < threshold:
        return 0.
    return chance*(1. + 72./max(12,e.get("hp",80)))


def decide(state):
    me = state.get("me") or {}
    if not me.get("alive"):
        return dict(IDLE)
    live = [e for e in state.get("enemies", ()) if e.get("alive")]
    enemies = [e for e in live if not e.get("fortress") and e.get("id") != "FORT"]
    if not enemies:
        return dict(IDLE)
    fort = next((e for e in live if e.get("fortress") or e.get("id") == "FORT"), None)
    aman = next((e for e in enemies if e.get("name") == "阿满"), None)
    x, y, ident = me["x"], me["y"], me["id"]
    frame, left = state.get("frame_id", 0), state.get("time_left", 90.)
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    walls = tuple((w["x"], w["y"], w["x"]+w["w"], w["y"]+w["h"]) for w in state.get("walls", ()))
    tag = (width, height, walls, ident, (fort["x"], fort["y"]) if fort else None)
    if tag != MEM.get("map") or frame < MEM.get("frame", -1) or left > MEM.get("left", left) + 0.01:
        MEM.clear()
        cover = [_inflate(w, 3) for w in walls]
        routes = [_inflate(w, 19) for w in walls]
        if fort:
            fx, fy = fort["x"], fort["y"]
            cover.append((fx-27, fy-27, fx+27, fy+27))
            routes.append((fx-44, fy-44, fx+44, fy+44))
        MEM.update(map=tag, body=[_inflate(w, 14.99) for w in walls], cover=cover,
                   routes=routes, speed=120., bullet_speed=340., dt=0.05, previous={}, ghosts={})
    if frame == MEM.get("frame") and left == MEM.get("left"):
        return dict(MEM["last"])
    elapsed = MEM.get("left", left)-left
    frames = frame - MEM.get("frame", frame)
    if frames > 0 and 0.005 <= elapsed / frames <= 0.25:
        MEM["dt"] = elapsed / frames
    dt, speed = MEM["dt"], MEM["speed"]
    old = MEM["previous"]
    if ident in old and frames == 1 and elapsed > 0:
        observed = math.hypot(x-old[ident][0], y-old[ident][1]) / elapsed
        if (me.get("last_action") in VECTORS and me.get("last_action") not in ("STAY", "NE", "SE", "SW", "NW")
                and not me.get("knockback_left") and 0.65*speed < observed < 1.45*speed):
            speed = MEM["speed"] = observed
    if state.get("bullets"):
        first = state["bullets"][0]
        observed = math.hypot(first["vx"], first["vy"])
        if observed > 1:
            MEM["bullet_speed"] = observed
    muzzle_speed, cover = MEM["bullet_speed"], MEM["cover"]
    velocities = {e["id"]: _motion(e, old.get(e["id"]), elapsed, speed) for e in enemies}
    ghosts, seen = _ghost_tracks(state, MEM["ghosts"], elapsed, x, y, speed)
    rounds = _bullets(state, x, y, ident, speed, cover, width, height)
    count = min(8, max(1, round(.30/dt)))
    near = _near_rounds(rounds, x, y, speed, count*dt)
    hazards = rounds + ghosts
    if fort and math.hypot(x-fort["x"], y-fort["y"]) < speed*HORIZON+75:
        hazards.append((fort["x"], fort["y"], 0., 0., 0., HORIZON, 42., 8.))
    ammo = me.get("ammo")
    if ammo is None or me.get("ammo_infinite"):
        ammo = 1000
    own_rank = (me.get("kills", 0), me.get("hp", 80), -me.get("deaths", 0))
    top = max((e.get("kills", 0), e.get("hp", 80), -e.get("deaths", 0)) for e in enemies)
    ahead = own_rank > top
    volleys = _volleys(me, enemies, left)
    duel = len(enemies) == 1
    press = ammo > 0 and (not ahead or (duel and enemies[0].get("ammo") == 0))
    crowd = len(enemies) >= 3
    target = min(enemies, key=lambda e: math.hypot(e["x"]-x, e["y"]-y) + e.get("hp", 80)*1.05
                 + (min(96., 16.*max(0, volleys[e["id"]][1]-3)) if e.get("hp", 80)>25 else 0.)
                 - (90 if _visible(x, y, e["x"], e["y"], cover) else 0)
                 - (22 if e["id"] == MEM.get("target") else 0))
    gx, gy = target["x"], target["y"]
    target_speed = velocities[target["id"]]
    d0 = math.hypot(gx-x, gy-y)
    desired = (190 if crowd else 138) if press else 295
    if duel:
        shots, hp = me.get("shots_fired", 0), target.get("hp", 80)
        if target["id"] != MEM.get("duel_id"):
            MEM.update(duel_id=target["id"], duel_shots=shots, duel_hp=hp)
        fired = shots - MEM["duel_shots"]
        evades = fired >= 5 and MEM["duel_hp"] - hp < 3*fired
        if press and (target.get("ammo") == 0 or left < 18 or evades):
            desired = 100
    direct = _visible(x, y, gx, gy, MEM["routes"])
    chase = press and not direct and (not crowd or left < 22 or
                                      (me.get("kills", 0) == 0 and target.get("hp", 80) <= 30))
    if chase and (frame >= MEM.get("replan", -1) or MEM.get("target") != target["id"]):
        MEM["way"] = _waypoint(x, y, gx, gy, MEM["routes"], width, height)
        MEM["replan"] = frame + 12
    way = MEM.get("way", (gx, gy)) if chase else (gx, gy)
    info = []
    for e in enemies:
        ex, ey, eid = e["x"], e["y"], e["id"]
        vx, vy = velocities[eid]
        distance = math.hypot(ex-x, ey-y)
        if distance < 2*speed*HORIZON + 60:
            hazards.append((ex, ey, vx, vy, 0., HORIZON, 31., 7.))
        if e.get("ammo") != 0 and distance > 1 and distance < 245 and _visible(ex, ey, x, y, cover):
            ux, uy = (x-ex)/distance, (y-ey)/distance
            risk = 0.75 if e.get("cooldown_ready") else 0.16
            hazards.append((ex+22*ux, ey+22*uy, muzzle_speed*ux, muzzle_speed*uy,
                            0., HORIZON, 16., risk))
        info.append((ex, ey, vx, vy, e.get("ammo") != 0))
    if fort and fort.get("aim_target_id") == ident and fort.get("cooldown_ready"):
        fx, fy = fort["x"], fort["y"]
        aim = math.atan2(y-fy, x-fx)
        error = abs((aim - fort.get("turret_angle", aim) + math.pi) % (2*math.pi) - math.pi)
        if error < 0.55:
            for angle in (aim-0.13, aim, aim+0.13):
                ux, uy = math.cos(angle), math.sin(angle)
                hazards.append((fx+34*ux, fy+34*uy, muzzle_speed*ux, muzzle_speed*uy,
                                0., HORIZON, 18., 0.95))
    best, movement, first_point = -HUGE, "STAY", (x, y)
    times = (min(dt, .18), .30, .57, HORIZON)
    for name, ax, ay in MOVES:
        px, py, t, path = x, y, 0., []
        wall_cost = 0.
        for end in times:
            span = end-t
            nx, ny = _slide(px, py, ax*speed*span, ay*speed*span, MEM["body"], width, height)
            if t == 0:
                step1 = (nx, ny)
                # The engine moves the tank before settling this tick's projectiles.
                path.append((t, end, nx, ny, 0., 0.))
            else:
                path.append((t, end, px, py, (nx-px)/span, (ny-py)/span))
            gap = _clearance(nx, ny, walls, width, height)
            wall_cost += span * (max(0., 29-gap)*0.9 + (180. if gap < 17.2 else 0.))
            px, py, t = nx, ny, end
        danger = sum(_sweep(path, h) for h in hazards)
        danger += _incoming_cost(x, y, ax, ay, speed, dt, count, near,
                                 MEM["body"], width, height)
        exposed = 0.
        for ex, ey, vx, vy, armed in info:
            distance = math.hypot(px-ex-.28*vx, py-ey-.28*vy)
            if armed and distance < 425 and _visible(px, py, ex, ey, cover):
                exposed += max(0., 425-distance) * (0.27 if crowd or not press else 0.10)
            exposed += max(0., 103-distance) * 0.63
        end_dist = math.hypot(px-gx, py-gy)
        if chase:
            tactic = 0.88 * (math.hypot(x-way[0], y-way[1]) - math.hypot(px-way[0], py-way[1]))
        else:
            tactic = (abs(d0-desired) - abs(end_dist-desired)) * (0.30 if crowd else 0.65)
        if press and _visible(px, py, gx, gy, cover):
            tactic += 12 if crowd else 24
            vx, vy = target_speed
            if not crowd and math.hypot(vx, vy) > speed*.65:
                cross = abs((gx-px)*vy - (gy-py)*vx) / max(1., end_dist*speed)
                tactic += 26. * (1. - min(1., cross))
        if fort:
            tactic -= max(0., 225-math.hypot(px-fort["x"], py-fort["y"])) * 0.36
        if not chase and d0 > 1:
            lateral = ((px-x)*(gy-y) - (py-y)*(gx-x)) / d0
            if MEM.get("side", 1) < 0:
                lateral = -lateral
            tactic += 0.18*lateral if press else 0.07*abs(lateral)
        if name == MEM.get("move"):
            tactic += 2.4
        if name != "STAY" and math.hypot(px-x, py-y) < 3:
            tactic -= 8.
        value = tactic - danger - exposed - wall_cost
        if value > best:
            best, movement, first_point = value, name, step1
    fire_id = None
    if ammo > 0 and me.get("cooldown_ready"):
        shots = [(_shot(*first_point, e, *velocities[e["id"]], muzzle_speed, cover, ammo, left), e["id"])
                 for e in enemies]
        quality, candidate = max(shots)
        if quality > 0:
            fire_id = candidate
        if fort and ammo>=3 and _visible(x,y,fort["x"],fort["y"],walls):
            fh = fort["hp"]
            if fh<=50 and (quality<=1.15 or fh<=25) or not fire_id and ammo>=45 and fh<=200: fire_id="FORT"
        if fire_id is None and ammo>25 and aman is not None and me.get("shots_fired",0)<aman.get("shots_fired",0):
            fire_id = max(enemies, key=lambda e: (e["x"]-x)**2 + (e["y"]-y)**2)["id"]
    if frame % 12 == 0 and movement != "STAY" and not chase and d0 > 1:
        ax, ay = VECTORS[movement]
        side = (ax*(gy-y) - ay*(gx-x))/d0
        if abs(side) > .55:
            MEM["side"] = 1 if side > 0 else -1
    action = {"move": movement, "fire": fire_id is not None, "target_id": fire_id}
    MEM.update(previous={e["id"]: (e["x"], e["y"]) for e in [me]+enemies}, ghosts=seen,
               frame=frame, left=left, target=target["id"], move=movement, last=action)
    return dict(action)

"""Lao Wang: bounded tactical planning for Tank Arena (standard library only).

Paste this entire file into Player code. Public entry point: decide(state).
No networking, files, threads or dependencies; memory contains observed state only.
"""
import math
import heapq

_Q = math.sqrt(.5)
_MOVES = (("STAY", 0., 0.), ("N", 0., -1.), ("NE", _Q, -_Q),
          ("E", 1., 0.), ("SE", _Q, _Q), ("S", 0., 1.),
          ("SW", -_Q, _Q), ("W", -1., 0.), ("NW", -_Q, -_Q))
_VECTORS = {m: (x, y) for m, x, y in _MOVES}
_MEM = {}
_INF = 1.e12


def _entry(x, y, vx, vy, box, end=1.):
    """First contact of a ray with a closed axis-aligned rectangle."""
    lo, hi = 0., end
    for p, v, a, b in ((x, vx, box[0], box[2]), (y, vy, box[1], box[3])):
        if abs(v) < 1.e-10:
            if p < a or p > b:
                return _INF
        else:
            t, u = (a - p) / v, (b - p) / v
            if t > u:
                t, u = u, t
            lo, hi = max(lo, t), min(hi, u)
            if lo > hi:
                return _INF
    return lo


def _clear(x, y, a, b, boxes):
    dx, dy = a - x, b - y
    return all(_entry(x, y, dx, dy, r) > 1. for r in boxes)


def _blocked(x, y, boxes, width, height):
    if x < 15 or y < 15 or x > width - 15 or y > height - 15:
        return True
    return any(r[0] < x < r[2] and r[1] < y < r[3] for r in boxes)


def _step(x, y, dx, dy, boxes, width, height):
    if not _blocked(x + dx, y + dy, boxes, width, height):
        return x + dx, y + dy
    if dx and not _blocked(x + dx, y, boxes, width, height):
        return x + dx, y
    if dy and not _blocked(x, y + dy, boxes, width, height):
        return x, y + dy
    return x, y


def _gap(x, y, walls, width, height):
    d = min(x, y, width - x, height - y)
    for a, b, c, e in walls:
        d = min(d, max(a - x, x - c, b - y, y - e))
    return d


def _expand(walls, r):
    return [(a - r, b - r, c + r, d + r) for a, b, c, d in walls]


def _rank(t):
    ident = str(t.get("id", "T99"))
    slot = int(ident[1:]) if ident[1:].isdigit() else 99
    return t.get("kills", 0), t.get("hp", 0), -t.get("deaths", 0), -slot


def _graph(walls, width, height, fort, pad):
    boxes = _expand(walls, pad)
    if fort:
        boxes.append((fort["x"] - 47, fort["y"] - 47,
                      fort["x"] + 47, fort["y"] + 47))
    nodes = []
    for a, b, c, d in boxes:
        for x, y in ((a - 1, b - 1), (a - 1, d + 1),
                     (c + 1, b - 1), (c + 1, d + 1)):
            if pad < x < width - pad and pad < y < height - pad:
                if not any(u < x < w and v < y < z for u, v, w, z in boxes):
                    nodes.append((x, y))
    edges = [[] for _ in nodes]
    for i, (x, y) in enumerate(nodes):
        for j in range(i):
            a, b = nodes[j]
            if _clear(x, y, a, b, boxes):
                distance = math.hypot(x - a, y - b)
                edges[i].append((j, distance))
                edges[j].append((i, distance))
    return boxes, nodes, edges


def _route(x, y, gx, gy, graph):
    boxes, nodes, edges = graph
    if _clear(x, y, gx, gy, boxes):
        return gx, gy
    n = len(nodes)
    distances, heap = [_INF] * n, []
    for i, (a, b) in enumerate(nodes):
        if _clear(a, b, gx, gy, boxes):
            distances[i] = math.hypot(gx - a, gy - b)
            heapq.heappush(heap, (distances[i], i))
    while heap:
        cost, i = heapq.heappop(heap)
        if cost != distances[i]:
            continue
        for j, length in edges[i]:
            new = cost + length
            if new < distances[j]:
                distances[j] = new
                heapq.heappush(heap, (new, j))
    best, point = _INF, (gx, gy)
    for i, (a, b) in enumerate(nodes):
        cost = distances[i] + math.hypot(x - a, y - b)
        if cost < best and _clear(x, y, a, b, boxes):
            best, point = cost, (a, b)
    return point


def _shot(x, y, enemy, vx, vy, speed, boxes, fort, dt, mine):
    """Score a legal auto-aim shot; the protocol has no aim/lead coordinates."""
    ex, ey = enemy["x"], enemy["y"]
    # Earlier slots have already moved when our shot is spawned.
    if _rank(enemy)[3] > _rank(mine)[3]:
        ex, ey = ex + vx * dt, ey + vy * dt
    dx, dy = ex - x, ey - y
    d = math.hypot(dx, dy)
    if d < 1:
        return 0.
    ux, uy = dx / d, dy / d
    mx, my = x + ux * 22, y + uy * 22
    if not _clear(mx, my, ex, ey, boxes):
        return 0.
    if fort and _entry(mx, my, ex - mx, ey - my,
                      (fort["x"] - 27, fort["y"] - 27,
                       fort["x"] + 27, fort["y"] + 27)) <= 1:
        return 0.
    rvx, rvy = ux * speed - vx, uy * speed - vy
    rx, ry = ex - mx, ey - my
    t = max(0., (rx * rvx + ry * rvy) / max(1., rvx * rvx + rvy * rvy))
    miss = max(abs(rx - rvx * t), abs(ry - rvy * t))
    # Delayed shots are uncertain even when the current measured velocity is zero.
    q = max(0., 1. - max(0., miss - 12.) / (21. + 12. * t))
    q *= 1. / (1. + .6 * t * t)
    if d < 105:
        q = max(q, .65 * (105 - d) / 60)
    return q


def decide(state):
    me = state.get("me") or {}
    enemies = [e for e in state.get("enemies", ())
               if e.get("alive", False) and e.get("id") and not e.get("fortress")]
    idle = {"move": "STAY", "fire": False, "target_id": None}
    if not me.get("alive", False) or not enemies:
        return idle
    mem = _MEM
    frame, left = state.get("frame_id", 0), state.get("time_left", 90.)
    width, height = state.get("map_width", 960), state.get("map_height", 600)
    x, y = float(me.get("x", 0)), float(me.get("y", 0))
    walls = [(w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"])
             for w in state.get("walls", ())]
    fort = next((e for e in state.get("enemies", ())
                 if e.get("alive") and e.get("fortress")), None)
    signature = (width, height, tuple(walls), bool(fort), me.get("id"))
    if (signature != mem.get("map") or frame < mem.get("frame", -1)
            or left > mem.get("left", left) + .01):
        mem.clear()
        mem.update(map=signature, speed=125., dt=.05, b_speed=340., pad=22.,
                   previous={}, frame=-1, left=left, turn=1 if _rank(me)[3] % 2 else -1)
    if frame == mem.get("frame") and left == mem.get("left") and "action" in mem:
        return dict(mem["action"])
    gap_frames = frame - mem.get("frame", frame)
    elapsed = mem.get("left", left) - left
    if gap_frames > 0 and elapsed > .0001:
        mem["dt"] = max(.01, min(1., elapsed / gap_frames))
    dt = mem["dt"]
    previous = mem.get("previous", {})
    velocities = {}
    observed_speed = []
    for tank in [me] + enemies:
        ident = tank["id"]
        old = previous.get(ident)
        vx = vy = 0.
        if old and elapsed > .0001:
            vx, vy = (tank["x"] - old[0]) / elapsed, (tank["y"] - old[1]) / elapsed
            v = math.hypot(vx, vy)
            dx1, dy1 = _VECTORS.get(tank.get("last_action"), (0., 0.))
            if v > 1 and gap_frames == 1:
                parts = [abs(vx / dx1)] if dx1 and abs(vx) > .2 else []
                if dy1 and abs(vy) > .2:
                    parts.append(abs(vy / dy1))
                if parts:
                    observed_speed.append(max(parts))
        velocities[ident] = vx, vy
    if observed_speed:
        current = max(observed_speed)
        if 5 < current < 2000:
            if abs(current - mem["speed"]) > 3:
                mem["speed"] = current
    speed = mem["speed"]
    for bullet in state.get("bullets", ()):
        v = math.hypot(bullet.get("vx", 0), bullet.get("vy", 0))
        if v > 1:
            mem["b_speed"] = v
            break
    bullet_speed = mem["b_speed"]
    gap = _gap(x, y, walls, width, height)
    if me.get("wall_touching") and gap + 3 > mem["pad"]:
        mem["pad"] = min(170., gap + 3)
        mem.pop("graph", None)
    if "graph" not in mem:
        mem["graph"] = _graph(walls, width, height, fort, mem["pad"])
    body_boxes, shot_boxes = _expand(walls, 15.), _expand(walls, 3.)
    ammo = me.get("ammo")
    unlimited = me.get("ammo_infinite", False) or ammo is None
    armed = unlimited or ammo > 0
    leading = all(_rank(me) > _rank(e) for e in enemies)
    low = me.get("hp", 100) <= max(25, me.get("max_hp", 100) * .3)
    protect = (leading and (me.get("kills", 0) > 0 or left < 28)) or not armed
    if fort and len(enemies) == 1 and not armed:
        protect = True
    target = min(enemies, key=lambda e:
                 math.hypot(e["x"] - x, e["y"] - y) + .9 * e.get("hp", 100)
                 - (90 if _clear(x, y, e["x"], e["y"], shot_boxes) else 0)
                 - (120 if left < 20 and _rank(e) > _rank(me) else 0)
                 - (15 if e["id"] == mem.get("target") else 0))
    tx, ty = target["x"], target["y"]
    tvx, tvy = velocities[target["id"]]
    dist = max(1., math.hypot(tx - x, ty - y))
    ux, uy = (tx - x) / dist, (ty - y) / dist
    transverse = abs(ux * tvy - uy * tvx)
    desired = 145. if transverse < speed * .45 else 100.
    if len(enemies) >= 4:
        desired += 45
    if low:
        desired += 55
    if left < 15 and not leading and armed:
        desired = min(desired, 100.)
    if protect:
        desired = 300.
    clear = _clear(x, y, tx, ty, shot_boxes)
    # Recompute the cached wall route only on tactical changes or every 8 ticks.
    replan = (frame - mem.get("plan_frame", -100) >= 8
              or target["id"] != mem.get("target")
              or protect != mem.get("protect")
              or math.hypot(x - mem.get("way", (x, y))[0],
                            y - mem.get("way", (x, y))[1]) < 18)
    if replan:
        if protect:
            # Find an attainable refuge with room to keep moving.
            points = [(x + ax * 155, y + ay * 155) for _, ax, ay in _MOVES[1:]]
            points += mem["graph"][1]
            best, goal = -_INF, (x, y)
            for a, b in points:
                if _gap(a, b, walls, width, height) < mem["pad"]:
                    continue
                if fort and max(abs(a - fort["x"]), abs(b - fort["y"])) < 80:
                    continue
                if not _clear(x, y, a, b, mem["graph"][0]):
                    continue
                safety = min(math.hypot(a - e["x"], b - e["y"]) for e in enemies)
                cover = sum(not _clear(a, b, e["x"], e["y"], shot_boxes) for e in enemies)
                value = min(500, safety) + 55 * cover - .22 * math.hypot(a - x, b - y)
                if fort:
                    value += .16 * math.hypot(a - fort["x"], b - fort["y"])
                if value > best:
                    best, goal = value, (a, b)
        else:
            goal = (tx + .30 * tvx, ty + .30 * tvy)
            if _blocked(goal[0], goal[1], body_boxes, width, height):
                goal = (tx, ty)
        mem["way"] = _route(x, y, goal[0], goal[1], mem["graph"])
        mem["plan_frame"] = frame
    way = mem.get("way", (tx, ty))
    history = mem.setdefault("history", [])
    history.append((x, y))
    if len(history) > 24:
        history.pop(0)
    if frame > mem.get("unstick", -1) and len(history) == 24:
        travel = sum(math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(history, history[1:]))
        if travel > 60 and math.hypot(x - history[0][0], y - history[0][1]) < 25:
            mem["turn"] *= -1
            mem["unstick"] = frame + 20
            history.clear()
    routing = not clear or not _clear(x, y, tx, ty, mem["graph"][0])
    if protect or routing:
        wx, wy = way[0] - x, way[1] - y
        norm = max(1., math.hypot(wx, wy))
        wx, wy = wx / norm, wy / norm
    else:
        radial = max(-1.5, min(1.5, (dist - desired) / 65.))
        sign = mem["turn"]
        wx = ux * radial - uy * sign * .85 + tvx / max(1., speed) * .35
        wy = uy * radial + ux * sign * .85 + tvy / max(1., speed) * .35
        norm = max(.1, math.hypot(wx, wy))
        wx, wy = wx / norm, wy / norm
    steps = min(14, max(2, math.ceil(.65 / dt)))
    horizon = steps * dt
    # Each bullet is clipped at its first wall/boundary; fortress rounds ignore walls.
    threats = []
    for b in state.get("bullets", ()):
        if b.get("owner_id") == me.get("id"):
            continue
        bx, by, vx, vy = b.get("x", 0), b.get("y", 0), b.get("vx", 0), b.get("vy", 0)
        bs = math.hypot(vx, vy)
        reach = (bs + speed) * horizon + 40
        distance = math.hypot(bx - x, by - y)
        if bs < 1 or distance > reach:
            continue
        end = horizon
        if vx > 0: end = min(end, (width - bx) / vx)
        elif vx < 0: end = min(end, -bx / vx)
        if vy > 0: end = min(end, (height - by) / vy)
        elif vy < 0: end = min(end, -by / vy)
        if not b.get("ignore_walls") and b.get("owner_id") != "FORT":
            for box in shot_boxes:
                end = min(end, _entry(bx, by, vx, vy, box, horizon))
        if end > 0:
            threats.append((max(0., distance - 25) / (bs + speed),
                            bx, by, vx, vy, end, 1., None))
    # Consider imminent new rounds, including the fortress's visible target lock.
    for e in enemies + ([fort] if fort else []):
        if e.get("ammo") == 0:
            continue
        if e.get("fortress") and e.get("aim_target_id") != me.get("id"):
            continue
        ex, ey = e["x"], e["y"]
        d = math.hypot(x - ex, y - ey)
        if not e.get("cooldown_ready") and d > 180:
            continue
        if d > min(370, bullet_speed * horizon + 60) or d < 1:
            continue
        if not e.get("fortress") and not _clear(ex, ey, x, y, shot_boxes):
            continue
        angle = math.atan2(y - ey, x - ex)
        for offset in ((-.13, 0., .13) if e.get("fortress") else (0.,)):
            ux1, uy1 = math.cos(angle + offset), math.sin(angle + offset)
            muzzle = 34 if e.get("fortress") else 22
            threats.append((d / (bullet_speed + speed), ex + ux1 * muzzle,
                            ey + uy1 * muzzle, ux1 * bullet_speed, uy1 * bullet_speed,
                            horizon, .8 if e.get("cooldown_ready") else .28, (e, offset)))
    threats.sort(key=lambda item: item[0])
    threats = threats[:32]
    # Predict observed enemy motion with the same slide rule as the C++ engine.
    bodies = []
    for e in enemies + ([fort] if fort else []):
        ex, ey = e["x"], e["y"]
        if math.hypot(ex - x, ey - y) > speed * horizon * 2 + 120:
            continue
        evx, evy = velocities.get(e["id"], (0., 0.))
        track = []
        for _ in range(steps):
            ex, ey = _step(ex, ey, evx * dt, evy * dt, body_boxes, width, height)
            track.append((ex, ey))
        bodies.append((e, track))
    best, action = None, idle
    ready = bool(me.get("cooldown_ready")) and armed
    previous_move = mem.get("move", "STAY")
    for move, ax, ay in _MOVES:
        px, py = x, y
        track = []
        cost = 0.
        collision = immediate = 0.
        for k in range(steps):
            px, py = _step(px, py, ax * speed * dt, ay * speed * dt, body_boxes, width, height)
            track.append((px, py))
            t = (k + 1) * dt
            clearance = _gap(px, py, walls, width, height)
            cost += max(0., mem["pad"] - clearance) ** 2 * .6 / steps
            for e, etrack in bodies:
                ex, ey = etrack[k]
                near = max(abs(px - ex), abs(py - ey))
                limit = 40 if e.get("fortress") else 30
                if near < limit + 2:
                    cost += 50000 / (1. + 4. * t)
                    if k == 0:
                        collision += 1
                elif near < limit + 22:
                    cost += (limit + 22 - near) * 6 / steps
                # Next-tick worst-case motion prevents surprise head-on rams.
                if k == 0 and not e.get("fortress"):
                    now = max(abs(px - e["x"]), abs(py - e["y"]))
                    if now < limit + speed * dt + 1:
                        cost += 12000
                        collision += .2
        for _, bx, by, vx, vy, end, weight, virtual in threats:
            if virtual:
                e, offset = virtual
                evx, evy = velocities.get(e["id"], (0., 0.))
                ex, ey = _step(e["x"], e["y"], evx * dt, evy * dt, body_boxes, width, height)
                sx, sy = track[0] if e.get("fortress") or _rank(e)[3] < _rank(me)[3] else (x, y)
                angle = math.atan2(sy - ey, sx - ex) + offset
                vx, vy = math.cos(angle) * bullet_speed, math.sin(angle) * bullet_speed
                muzzle = 34 if e.get("fortress") else 22
                bx, by = ex + vx / bullet_speed * muzzle, ey + vy / bullet_speed * muzzle
            hit, close = _INF, _INF
            for k, (px, py) in enumerate(track):
                start = k * dt
                if start >= end:
                    break
                duration = min(dt, end - start)
                rx, ry = bx + vx * start - px, by + vy * start - py
                at = _entry(rx, ry, vx, vy, (-19., -19., 19., 19.), duration)
                if at <= duration:
                    hit = start + at
                    break
                ct = max(0., min(duration, -(rx * vx + ry * vy) / max(1., vx * vx + vy * vy)))
                close = min(close, max(abs(rx + vx * ct), abs(ry + vy * ct)))
            if hit < _INF:
                cost += weight * 7000 / (1. + 5. * hit)
                if hit <= dt:
                    immediate += weight
            elif close < 28:
                cost += weight * (28 - close) * 1.5
        px, py = track[-1]
        progress = ((px - x) * wx + (py - y) * wy) * .65
        if protect or routing:
            progress += .35 * (math.hypot(x - way[0], y - way[1])
                               - math.hypot(px - way[0], py - way[1]))
        if not protect:
            progress += .12 * (abs(dist - desired) - abs(math.hypot(px - tx, py - ty) - desired))
        # Keep room to turn; a trapped diagonal must not look like actual motion.
        value = progress - cost + min(65., _gap(px, py, walls, width, height)) * .06
        if me.get("wall_touching"):
            value += 12 * (min(mem["pad"] + 8, _gap(px, py, walls, width, height)) - gap)
        if fort:
            value += .8 * (min(300., math.hypot(px - fort["x"], py - fort["y"]))
                           - min(300., math.hypot(x - fort["x"], y - fort["y"])))
        if move == previous_move:
            value += .8
        if move != "STAY" and math.hypot(px - x, py - y) < .1:
            value -= 8
        # Shooting target can differ from the navigation target: take easy finishes.
        fire_target, fire_value = None, 0.
        if ready:
            sx, sy = track[0]
            for e in enemies:
                evx, evy = velocities[e["id"]]
                q = _shot(sx, sy, e, evx, evy, bullet_speed, shot_boxes, fort, dt, me)
                threshold = .50
                if not unlimited and ammo <= 6:
                    threshold = .70
                if left < 12:
                    threshold -= .22
                if e.get("hp", 100) <= 25:
                    threshold -= .12
                if q < threshold:
                    continue
                v = q * (1. + 60. / max(20, e.get("hp", 100)))
                if v > fire_value:
                    fire_target, fire_value = e["id"], v
            value += min(9., fire_value * 3.)
        score = (-collision, -immediate, value)
        if best is None or score > best:
            best = score
            action = {"move": move, "fire": bool(ready and fire_target), "target_id": fire_target}
    mem.update(previous={t["id"]: (t["x"], t["y"]) for t in [me] + enemies},
               frame=frame, left=left, move=action["move"], target=target["id"], protect=protect,
               action=dict(action))
    return action

"""Tank Arena v3: duel spacing and fortress evasion."""
import heapq
from math import atan2, ceil, cos, hypot, inf, sin, sqrt

BULLET_DAMAGE = 25  # Default match setting.
_DIAG = sqrt(0.5)
_MOVES = {"N": (0, -1), "NE": (_DIAG, -_DIAG), "E": (1, 0),
          "SE": (_DIAG, _DIAG), "S": (0, 1), "SW": (-_DIAG, _DIAG),
          "W": (-1, 0), "NW": (-_DIAG, -_DIAG), "STAY": (0, 0)}
_IDLE = {"move": "STAY", "fire": False, "target_id": None}
_mem = {}


def _clearance(x, y, walls, width, height):
    gap = min(x, y, width - x, height - y)
    for l, t, r, b in walls:
        gap = min(gap, max(l - x, x - r, t - y, y - b))
    return gap


def _ray(x, y, dx, dy, walls, pad):
    endx, endy = x + dx, y + dy
    left, right = min(x, endx) - pad, max(x, endx) + pad
    top, bottom = min(y, endy) - pad, max(y, endy) + pad
    limit = 1.0
    for l, t, r, b in walls:
        if right < l or left > r or bottom < t or top > b:
            continue
        a, z = 0.0, limit
        for delta, lo, hi in ((dx, l-pad-x, r+pad-x), (dy, t-pad-y, b+pad-y)):
            if delta > 0:
                a, z = max(a, lo/delta), min(z, hi/delta)
            elif delta < 0:
                a, z = max(a, hi/delta), min(z, lo/delta)
        if a <= z:
            limit = a
    return limit


def _graph(walls, w, h):
    stride = max(48, ceil(max(w, h)/22))
    pts, indexes = [], {}
    for j, y in enumerate(range(31, int(h)-22, stride)):
        for i, x in enumerate(range(31, int(w)-22, stride)):
            if _clearance(x, y, walls, w, h) >= 20:
                indexes[i, j] = len(pts)
                pts.append((x, y))
    links = [[] for _ in pts]
    for (i, j), a in indexes.items():
        x, y = pts[a]
        for di, dj in ((1, 0), (0, 1), (1, 1), (-1, 1)):
            b = indexes.get((i+di, j+dj))
            if b is None:
                continue
            dx, dy = stride*di, stride*dj
            if _ray(x, y, dx, dy, walls, 17) >= 1:
                d = hypot(dx, dy)
                links[a].append((b, d))
                links[b].append((a, d))
    return pts, links


def _waypoint(x, y, target, others, fort, walls, defend, desired, alert):
    pts, links = _mem['graph']
    tx, ty = target['x'], target['y']
    costs, parents, heap = {}, {}, []
    for a, (px, py) in enumerate(pts):
        dx, dy = px-x, py-y
        if abs(dx) <= 92 and abs(dy) <= 92 and _ray(x, y, dx, dy, walls, 15) >= 1:
            d = hypot(dx, dy)
            costs[a], parents[a] = d, -1
            heapq.heappush(heap, (d, a))
    best, goal = -inf, -1
    while heap:
        travel, a = heapq.heappop(heap)
        if travel != costs[a]:
            continue
        px, py = pts[a]
        dx, dy = tx-px, ty-py
        distance = hypot(dx, dy)
        visible = _ray(px, py, dx, dy, walls, 3) >= 1
        if defend:
            near = min(hypot(e['x']-px, e['y']-py) for e in others)
            value = min(near, 470)*0.88 - visible*108 - 0.46*travel
        else:
            value = -abs(distance-desired)*0.66 + visible*135 - 0.35*travel
        if fort:
            fd = hypot(px-fort['x'], py-fort['y'])
            value -= max(0, 215-fd)*1.1
            if alert:
                w, h = _mem['map'][1:]
                space = _clearance(px, py, walls, w, h)
                value += min(85, space)*.55 + visible*135
                value -= max(0, 100-min(px, py, w-px, h-py))*.75
        if value > best:
            best, goal = value, a
        for b, edge in links[a]:
            step = travel+edge
            if step < costs.get(b, inf):
                costs[b], parents[b] = step, a
                heapq.heappush(heap, (step, b))
    if goal < 0:
        return (x, y) if defend else (tx, ty)
    while parents[goal] >= 0:
        px, py = pts[goal]
        if _ray(x, y, px-x, py-y, walls, 19) >= 1:
            break
        goal = parents[goal]
    return pts[goal]


def _observe(state, me, foes, walls, w, h):
    frame = state.get('frame_id', 0)
    left = state.get('time_left', 90)
    if (_mem.get('map') != (walls, w, h) or _mem.get('id') != me.get('id')
            or frame < _mem.get('frame', 0) or left > _mem.get('left', left)+0.001):
        _mem.clear()
        _mem.update(map=(walls, w, h), id=me.get('id'), graph=_graph(walls, w, h),
                    frame=frame, left=left, dt=0.05, speed=125., shot=340.,
                    tracks={}, nav=None, waypoint=(me['x'], me['y']), replan=0, band=17.)
    frames = frame-_mem['frame']
    elapsed = _mem['left']-left
    if frames > 0 and 0.009 <= elapsed/frames <= 1.001:
        _mem['dt'] = elapsed/frames
    dt = _mem['dt']
    speeds = []
    for tank in [me]+foes:
        tid = tank['id']
        px, py = tank['x'], tank['y']
        old = _mem['tracks'].get(tid)
        vx = vy = 0.
        if old and frames == 1:
            vx, vy = (px-old[0])/dt, (py-old[1])/dt
            ux, uy = _MOVES.get(tank.get('last_action'), (0, 0))
            if ux and vx/ux > 9:
                speeds.append(vx/ux)
            elif uy and vy/uy > 9:
                speeds.append(vy/uy)
        _mem['tracks'][tid] = (px, py, vx, vy)
    if speeds:
        _mem['speed'] = min(500., max(10., sorted(speeds)[len(speeds)//2]))
    bullets = state.get('bullets', ())
    for b in bullets:
        s = hypot(b.get('vx', 0), b.get('vy', 0))
        if s > 0:
            _mem['shot'] = s
            break
    gap = _clearance(me['x'], me['y'], walls, w, h)
    if me.get('wall_touching'):
        _mem['band'] = max(_mem['band'], gap+1)
    elif frames > 0:
        _mem['band'] = max(15., min(_mem['band'], gap))
    _mem.update(frame=frame, left=left)
    return dt, _mem['speed'], _mem['shot']


def _leads(mine, my_id, enemies):
    return all(mine + (my_id < e['id'],) > (e.get('kills', 0), e.get('hp', 100), False) for e in enemies)


def _targets(me, foes, shot_walls, shot):
    x, y = me['x'], me['y']
    candidates = []
    for e in foes:
        dx, dy = e['x']-x, e['y']-y
        d = max(1., e['distance'])
        _, _, vx, vy = _mem['tracks'][e['id']]
        radial = (vx*dx+vy*dy)/d
        lateral = abs(vx*dy-vy*dx)/d
        flight = max(0., d-39)/max(10., shot-radial)
        offset = lateral*flight
        clear = _ray(x, y, dx, dy, shot_walls, 3) >= 1.
        quality = max(0.06, 1.-max(0., offset-8)/42)
        quality *= 1./(1.+flight*0.55)
        hp = e.get('hp', 100)
        pick = (quality*62 + clear*58 - min(d, 1000)*0.09
                + (1.-hp/max(1, e.get('max_hp', 100)))*45
                + (hp <= BULLET_DAMAGE)*24 + min(3, e.get('kills', 0))*5)
        candidates.append((pick, e, quality, clear, lateral))
    return candidates


def _threats(state, me, foes, fort, walls, horizon, speed, shot):
    x, y = me['x'], me['y']
    shots = []
    for b in state.get('bullets', ()):
        if b.get('owner_id') == me['id']:
            continue
        bx, by, vx, vy = (b.get(k, 0) for k in ('x', 'y', 'vx', 'vy'))
        rx, ry = x-bx, y-by
        v2 = vx*vx+vy*vy
        if not v2:
            continue
        t = min(horizon, max(0., (rx*vx+ry*vy)/v2))
        if hypot(rx-vx*t, ry-vy*t) > 34+speed*horizon:
            continue
        end = horizon
        if not (b.get('ignore_walls') or b.get('owner_id')=='FORT'):
            end *= _ray(bx, by, vx*end, vy*end, walls, 3)
        if end > 0:
            shots.append((bx, by, vx, vy, end, 1.))
    for e in foes:
        d = e['distance']
        if (d < 1 or d > min(330, shot*horizon+48) or not e.get('cooldown_ready')
                or e.get('ammo') == 0):
            continue
        ex, ey = e['x'], e['y']
        ux, uy = (x-ex)/d, (y-ey)/d
        if _ray(ex, ey, x-ex, y-ey, walls, 3) >= 1:
            shots.append((ex+22*ux, ey+22*uy, shot*ux, shot*uy, horizon, .48))
    if fort and fort.get('aim_target_id') == me['id'] and fort.get('cooldown_ready'):
        a = atan2(y-fort['y'], x-fort['x'])
        if cos(a-fort.get('turret_angle', a)) > .94:
            for da in (-.13, 0, .13):
                ux, uy = cos(a+da), sin(a+da)
                shots.append((fort['x']+34*ux, fort['y']+34*uy, shot*ux, shot*uy, horizon, .48))
    if len(shots)>32:
        shots.sort(key=lambda b: hypot(x-b[0], y-b[1])/max(1, hypot(b[2], b[3])))
        shots = shots[:32]
    return shots


def _advance(x, y, dx, dy, n, walls, w, h):
    nx, ny = x+n*dx, y+n*dy
    if (15 <= nx <= w-15 and 15 <= ny <= h-15 and
            _ray(x, y, n*dx, n*dy, walls, 14.999) >= 1):
        return nx, ny
    for _ in range(n):
        if _clearance(x+dx, y+dy, walls, w, h) >= 15:
            x, y = x+dx, y+dy
        elif dx and _clearance(x+dx, y, walls, w, h) >= 15:
            x += dx
        elif dy and _clearance(x, y+dy, walls, w, h) >= 15:
            y += dy
        else:
            break
    return x, y


def _danger(b, x, y, nx, ny, start, end, dt):
    bx, by, vx, vy, life, weight = b
    span = min(life, end)-start
    if span <= 0:
        return 0.
    if start == 0 and weight == 1 and abs(bx-nx) <= 18+abs(vx)*dt and abs(by-ny) <= 18+abs(vy)*dt:
        steps = max(1, ceil(hypot(vx, vy)*dt/4))
        for i in range(1, steps+1):
            at = dt*i/steps
            if at <= life and abs(bx+vx*at-nx) <= 18 and abs(by+vy*at-ny) <= 18:
                return 1800.
    ux, uy = (nx-x)/(end-start), (ny-y)/(end-start)
    rx, ry = bx+vx*start-x-ux*dt*.5, by+vy*start-y-uy*dt*.5
    dx, dy = vx-ux, vy-uy
    div = dx*dx+dy*dy
    t = min(span, max(0., -(rx*dx+ry*dy)/div)) if div else 0.
    radius = 18*(abs(dx)+abs(dy))/sqrt(div) if div else 24.
    miss = hypot(rx+t*dx, ry+t*dy)-radius
    if miss >= 12:
        return 0.
    penalty = (12-miss)*3 + (max(0., 2-miss)*5)
    return weight*penalty/(.55+start+t)


def decide(state: dict) -> dict:
    me = state.get('me') or {}
    if not me.get('alive') or not {'id', 'x', 'y'} <= me.keys():
        return dict(_IDLE)
    foes, fort = [], None
    for e in state.get('enemies', ()):
        if not e.get('alive') or not e.get('id') or 'x' not in e or 'y' not in e:
            continue
        if e.get('fortress') or e['id'] == 'FORT':
            fort = e
        elif e['id'] != me['id']:
            if 'distance' not in e:
                e = dict(e, distance=hypot(e['x']-me['x'], e['y']-me['y']))
            foes.append(e)
    if not foes:
        return dict(_IDLE)
    x, y = me['x'], me['y']
    w, h = state.get('map_width', 960), state.get('map_height', 600)
    walls = tuple((s['x'], s['y'], s['x']+s['w'], s['y']+s['h']) for s in state.get('walls', ()))
    dt, speed, shot = _observe(state, me, foes, walls, w, h)
    frame, left = _mem['frame'], _mem['left']
    shot_walls = walls
    if fort:
        fx, fy = fort['x'], fort['y']
        shot_walls += ((fx-24, fy-24, fx+24, fy+24),)
    candidates = _targets(me, foes, shot_walls, shot)
    _, target, _, visible, lateral = max(candidates, key=lambda c:c[0])
    ammo = me.get('ammo')
    infinite = ammo is None or me.get('ammo_infinite')
    mine = (me.get('kills', 0), me.get('hp', 100))
    ahead = _leads(mine, me['id'], foes)
    duel = len(foes) == 1
    armed_foe = target.get('ammo') != 0
    alert = bool(fort and fort.get('aim_target_id') in ('', me['id']))
    hold_lead = duel or left < 12 or mine[0] > max(e.get('kills', 0) for e in foes)
    defend = (ammo == 0 and not duel) or (ahead and hold_lead and not alert)
    standoff = duel and not infinite and not fort and armed_foe and (ahead or left > 35)
    desired = 84 if lateral > speed*.45 or not armed_foe else 155
    if fort and duel:
        defend = True
    elif standoff:
        desired, defend = 245, False
    elif duel and not ahead:
        desired = 65
    elif len(foes) > 2:
        desired += 35
    seeking_lane = not defend and not visible
    navkey = (target['id'], defend, alert, desired if not infinite or fort else 0)
    if _mem['nav'] != navkey or frame >= _mem['replan']:
        _mem['waypoint'] = _waypoint(x, y, target, foes, fort, walls, defend, desired, alert)
        _mem['nav'] = navkey
        _mem['replan'] = frame+max(2, round(.65/dt))
    gx, gy = _mem['waypoint']
    tx, ty, vx_target, vy_target = _mem['tracks'][target['id']]
    direct = visible and _ray(x, y, tx-x, ty-y, walls, 16) >= 1
    middle = min(8, max(1, round(.18/dt)))
    tail = min(24, max(1, round((.69 if alert else .38)/dt)))
    if seeking_lane and not alert and not state.get('bullets'):
        ticks_to_turn = max(1, ceil(hypot(gx-x, gy-y)/(speed*dt)))
        middle = min(middle, ticks_to_turn)
        tail = min(tail, max(1, ticks_to_turn-middle))
    horizon = (1+middle+tail)*dt
    threats = _threats(state, me, foes, fort, walls, horizon, speed, shot)
    local = tuple(v for v in walls if v[0]-speed*horizon-30 <= x <= v[2]+speed*horizon+30
                  and v[1]-speed*horizon-30 <= y <= v[3]+speed*horizon+30)
    crossfire = [e for e in foes if e['distance'] < 360 and e.get('ammo') != 0
                 and (e is not target or defend)]
    nearest = min(e['distance'] for e in foes)
    nearby = [e for e in foes if e['distance'] < 90+2*speed*horizon]
    if fort and hypot(fort['x']-x, fort['y']-y)<100+speed*horizon:
        nearby.append(fort)
    gap0 = _clearance(x, y, walls, w, h)
    if fort:
        fx, fy = fort['x'], fort['y']
        fd = max(1., hypot(x-fx, y-fy))
        tangx, tangy = (fy-y)/fd, (x-fx)/fd
        dist = max(1., hypot(tx-fx, ty-fy))
        enemy_ux, enemy_uy = (tx-fx)/dist, (ty-fy)/dist
        oldx, oldy = _MOVES.get(me.get('last_action'), (0, 0))
        previous_tangent = oldx*tangx + oldy*tangy
    best, move = -inf, 'STAY'
    for name, (ux, uy) in _MOVES.items():
        px, py, t = x, y, 0.
        bullet_costs = [0.]*len(threats)
        body_cost = 0.
        for stage, n in enumerate((1, middle, tail)):
            nx, ny = _advance(px, py, ux*speed*dt, uy*speed*dt, n, local, w, h)
            if stage == 0:
                first_x, first_y = nx, ny
            if stage == 1:
                mx, my = nx, ny
            end = t+n*dt
            for i, b in enumerate(threats):
                bullet_costs[i] = max(bullet_costs[i], _danger(b, px, py, nx, ny, t, end, dt))
            for e in nearby:
                _, _, vx, vy = _mem['tracks'].get(e['id'], (0, 0, 0, 0))
                rx, ry = px-e['x']-vx*t, py-e['y']-vy*t
                dx, dy = nx-px-vx*(end-t), ny-py-vy*(end-t)
                div = dx*dx+dy*dy
                q = min(1., max(0., -(rx*dx+ry*dy)/div)) if div else 0.
                gap = max(abs(rx+q*dx), abs(ry+q*dy))-(40 if e is fort else 30)
                collision = max(0., 15-gap)*8 + max(0., 2-gap)*30
                body_cost = max(body_cost, collision/(.4+t+q*(end-t)))
            px, py, t = nx, ny, end
        gap = _clearance(px, py, walls, w, h)
        score = -sum(bullet_costs)*(5 if fort else 1)-body_cost
        if duel and (not infinite or fort):
            first_gap = _clearance(first_x, first_y, local, w, h)
            score -= max(0., _mem['band']+2-first_gap)*45
        score -= max(0., _mem['band']+4-gap)*2.6
        if me.get('wall_touching'):
            score += min(40., gap-gap0)*1.8
        score += min(gap, 55)*.11
        if defend or not direct:
            start_dist = hypot(gx-x, gy-y)
            progress = start_dist-hypot(gx-px, gy-py)
            early = start_dist-hypot(gx-mx, gy-my)
            if seeking_lane and start_dist <= speed*dt*(1+middle):
                early = max(early, start_dist-hypot(gx-first_x, gy-first_y))
            score += max(progress, early)*.85 + early*(.25 if defend else .65)
            if seeking_lane and _ray(first_x, first_y, tx-first_x, ty-first_y, walls, 3) >= 1:
                score += 32
            if seeking_lane and me.get('idle_seconds', 0) > .7:
                score += min(30., early)*.9
        else:
            lead = min(1., nearest/speed*.45) if duel else 0.
            d = hypot(tx+vx_target*lead-px, ty+vy_target*lead-py)
            score -= abs(d-desired)*.38
            if standoff:
                score += min(95., gap)*1.3
                score += min(90., _clearance(mx, my, local, w, h))*.25
                score -= max(0., 120-d)*2
            elif duel and not armed_foe:
                score -= d*.8
            sight = _ray(px, py, tx-px, ty-py, walls, 3)>=1
            score -= 18*(not sight)
        if defend or (nearest < 140 and desired > 65):
            future = min(hypot(e['x']-px, e['y']-py) for e in foes)
            safe_range = 200. if defend else 105.
            score += (min(safe_range, future)-min(safe_range, nearest))*(.75 if defend else .4)
        for e in crossfire:
            dx, dy = e['x']-px, e['y']-py
            dist = hypot(dx, dy)
            if dist < 265 and _ray(px, py, dx, dy, walls, 3) >= 1:
                score -= (265-dist)*.48
        for e in nearby:
            d = e.get('distance', 999.)
            if e is fort or e.get('ammo') == 0 or d >= 170 or d < 1:
                continue
            side = abs((px-x)*(e['y']-y)-(py-y)*(e['x']-x))/d
            score += min(44., side)*.8*(1-d/190)
            if d < 112:
                future = hypot(e['x']-px, e['y']-py)
                score -= max(0., 112-future)*.72
        if fort:
            fd = hypot(fx-px, fy-py)
            score -= max(0., 235-fd)*1.25
            if fort.get('aim_target_id') == me['id']:
                score -= max(0., 300-fd)*1.0
            tangent = (px-x)*tangx + (py-y)*tangy
            score += abs(tangent)*2 + tangent*previous_tangent*.6
            radial = (px-fx)*enemy_ux + (py-fy)*enemy_uy
            score += min(450., fd)*1.3 - radial*1.8
            score += min(330., hypot(tx-px, ty-py))*.6
            score += min(92, px, py, w-px, h-py)*.6 + min(gap, 64)*.3
        score += 1.8*(name==me.get('last_action')) + .2*(name=='STAY')
        if score > best:
            best, move = score, name
    shoot = None
    if me.get('cooldown_ready') and (infinite or ammo>0):
        choices = []
        stepx, stepy = _MOVES[move]
        sx, sy = _advance(x, y, stepx*dt*speed, stepy*dt*speed, 1, local, w, h)
        for pick, e, quality, _, _ in candidates:
            ex, ey, vx, vy = _mem['tracks'][e['id']]
            if e['id'] < me['id']:
                ex, ey = _advance(ex, ey, vx*dt, vy*dt, 1, walls, w, h)
            dx, dy = ex-sx, ey-sy
            dist = hypot(dx, dy)
            if dist < 1:
                continue
            ux, uy = dx/dist, dy/dist
            travel = max(0., dist - 22 - 18/max(abs(ux), abs(uy)))
            bx, by = sx+22*ux, sy+22*uy
            if _ray(bx, by, ux*travel, uy*travel, shot_walls, 3) < 1:
                continue
            eta = travel/max(1., shot - vx*ux - vy*uy)
            if eta > max(dt, left) + .001:
                continue
            minimum = .14 if infinite or fort else (.38 if ammo > 8 else .55)
            if left < 9:
                minimum *= .35
            reserve = not fort and not infinite and ammo <= 9 and dist > 130 and left > 12
            duel_reserve = duel and not fort and not infinite and left > 8 and dist > 135 and armed_foe
            if (duel_reserve or (reserve and not e.get('wall_touching'))) and e.get('idle_seconds', 0) < 1:
                continue
            if quality < minimum:
                continue
            value = pick + quality*55
            if left <= 3 or (not infinite and ammo <= 2):
                hp_after = e.get('hp', 100) - BULLET_DAMAGE
                after = (mine[0] + (hp_after <= 0), mine[1])
                beats_target = hp_after <= 0 or _leads(after, me['id'], [dict(e, hp=hp_after)])
                if not ahead and beats_target and _leads(after, me['id'], (f for f in foes if f is not e)):
                    value += 230 * quality
            choices.append((value, e['id']))
        if choices:
            shoot = max(choices)[1]
    return {"move": move, "fire": shoot is not None, "target_id": shoot}
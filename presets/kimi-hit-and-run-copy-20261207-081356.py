"""First-place strategy with predictive, wall-piercing fortress-fan evasion."""
import heapq
import math

_DIAG = math.sqrt(0.5)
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
    """Fraction of the segment at its first rectangle impact, or 1 if clear."""
    endx, endy = x + dx, y + dy
    left, right = min(x, endx) - pad, max(x, endx) + pad
    top, bottom = min(y, endy) - pad, max(y, endy) + pad
    limit = 1.0
    for l, t, r, b in walls:
        if right < l or left > r or bottom < t or top > b:
            continue
        a, z = 0.0, limit
        if dx:
            lo, hi = (l-pad-x)/dx, (r+pad-x)/dx
            if lo > hi:
                lo, hi = hi, lo
            a, z = max(a, lo), min(z, hi)
        if dy:
            lo, hi = (t-pad-y)/dy, (b+pad-y)/dy
            if lo > hi:
                lo, hi = hi, lo
            a, z = max(a, lo), min(z, hi)
        if a <= z:
            limit = a
    return limit

def _graph(walls, w, h):
    stride = max(48, math.ceil(max(w, h)/22))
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
                d = math.hypot(dx, dy)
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
            d = math.hypot(dx, dy)
            costs[a], parents[a] = d, -1
            heapq.heappush(heap, (d, a))
    best, goal = -math.inf, -1
    while heap:
        travel, a = heapq.heappop(heap)
        if travel != costs[a]:
            continue
        px, py = pts[a]
        dx, dy = tx-px, ty-py
        distance = math.hypot(dx, dy)
        visible = _ray(px, py, dx, dy, walls, 3) >= 1
        if defend:
            near = min(math.hypot(e['x']-px, e['y']-py) for e in others)
            value = min(near, 470)*.94 - visible*112 - .44*travel
        else:
            value = -abs(distance-desired)*.66 + visible*135 - .35*travel
        if fort:
            fd = math.hypot(px-fort['x'], py-fort['y'])
            value -= max(0, 255-fd)*1.55
            if alert:
                w, h = _mem['map'][1:]
                space = _clearance(px, py, walls, w, h)
                value += min(85, space)*.85 + visible*35
                value -= max(0, 125-min(px, py, w-px, h-py))*1.15
                value += min(fd, 430)*.16
        if value > best:
            best, goal = value, a
        for b, edge in links[a]:
            step = travel+edge
            if step < costs.get(b, math.inf):
                costs[b], parents[b] = step, a
                heapq.heappush(heap, (step, b))
    if goal < 0:
        return ((x, y) if defend else (tx, ty))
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
    for b in state.get('bullets', ()):
        s = math.hypot(b.get('vx', 0), b.get('vy', 0))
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

def _targets(me, foes, walls, shot, fort):
    x, y = me['x'], me['y']
    candidates = []
    lead = max([me.get('kills', 0)]+[e.get('kills', 0) for e in foes])
    for e in foes:
        dx, dy = e['x']-x, e['y']-y
        d = max(1., e['distance'])
        _, _, vx, vy = _mem['tracks'][e['id']]
        radial = (vx*dx+vy*dy)/d
        lateral = abs(vx*dy-vy*dx)/d
        flight = max(0., d-39)/max(10., shot-radial)
        offset = lateral*flight
        clear = _ray(x, y, dx, dy, walls, 3) >= 1.
        if clear and fort:
            body = ((fort['x']-27, fort['y']-27, fort['x']+27, fort['y']+27), )
            clear = _ray(x, y, dx, dy, body, 0) >= 1
        quality = max(.06, 1.-max(0., offset-8)/42)/(1.+flight*.55)
        hp = e.get('hp', 100)
        pick = (quality*62 + clear*58 - min(d, 1000)*.09
                + (1.-hp/max(1, e.get('max_hp', 100)))*45 + (hp <= 25)*28
                + min(3, e.get('kills', 0))*5)
        if me.get('kills', 0) < lead and e.get('kills', 0) == lead:
            pick += 24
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
        if math.hypot(rx-vx*t, ry-vy*t) > 34+speed*horizon:
            continue
        end = horizon
        fort_round = b.get('ignore_walls') or b.get('owner_id') == 'FORT'
        if not fort_round:
            end *= _ray(bx, by, vx*end, vy*end, walls, 3)
        if end > 0:
            shots.append((bx, by, vx, vy, end, 2.65 if fort_round else 1.))
    for e in foes:
        d = e['distance']
        if (d < 1 or d > min(330, shot*horizon+48) or not e.get('cooldown_ready')
                or e.get('ammo') == 0):
            continue
        ex, ey = e['x'], e['y']
        ux, uy = (x-ex)/d, (y-ey)/d
        if _ray(ex, ey, x-ex, y-ey, walls, 3) >= 1:
            shots.append((ex+22*ux, ey+22*uy, shot*ux, shot*uy, horizon, .48))
    if fort and fort.get('aim_target_id') == me['id']:
        a = math.atan2(y-fort['y'], x-fort['x'])
        alignment = math.cos(a-fort.get('turret_angle', a))
        if alignment > .90:
            cycle = max(.05, fort.get('cooldown_duration') or .28)
            urgency = min(4., .28/cycle)
            weight = (.72 if fort.get('cooldown_ready') else .26)*urgency
            for da in (-.13, 0., .13):
                ux, uy = math.cos(a+da), math.sin(a+da)
                shots.append((fort['x']+34*ux, fort['y']+34*uy, shot*ux, shot*uy, horizon, weight))
    if len(shots)>36:
        shots.sort(key=lambda b: math.hypot(x-b[0], y-b[1])/max(1, math.hypot(b[2], b[3])))
        shots = shots[:36]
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
    ux, uy = (nx-x)/(end-start), (ny-y)/(end-start)
    rx, ry = bx+vx*start-x-ux*dt*.5, by+vy*start-y-uy*dt*.5
    dx, dy = vx-ux, vy-uy
    div = dx*dx+dy*dy
    t = min(span, max(0., -(rx*dx+ry*dy)/div)) if div else 0.
    radius = 18*(abs(dx)+abs(dy))/math.sqrt(div) if div else 24.
    miss = math.hypot(rx+t*dx, ry+t*dy)-radius
    if miss >= 12:
        return 0.
    penalty = (12-miss)*3 + (max(0., 2-miss)*5)
    return weight*penalty/(.55+start+t)

def decide(state: dict) -> dict:
    """Play for first place while treating fortress bursts as wall-piercing fans."""
    me = state.get('me') or {}
    if not me.get('alive') or not all(k in me for k in ('id', 'x', 'y')):
        return dict(_IDLE)
    foes, fort = [], None
    for e in state.get('enemies', ()):
        if not e.get('alive') or not e.get('id') or 'x' not in e or 'y' not in e:
            continue
        if e.get('fortress') or e['id'] == 'FORT':
            fort = e
        elif e['id'] != me['id']:
            if 'distance' not in e:
                e = dict(e, distance=math.hypot(e['x']-me['x'], e['y']-me['y']))
            foes.append(e)
    if not foes:
        return dict(_IDLE)
    x, y = me['x'], me['y']
    w, h = state.get('map_width', 960), state.get('map_height', 600)
    walls = tuple((s['x'], s['y'], s['x']+s['w'], s['y']+s['h']) for s in state.get('walls', ()))
    dt, speed, shot = _observe(state, me, foes, walls, w, h)
    frame, left = _mem['frame'], _mem['left']
    candidates = _targets(me, foes, walls, shot, fort)
    _, target, _, visible, lateral = max(candidates, key=lambda c:c[0])
    ammo = me.get('ammo')
    infinite = ammo is None or me.get('ammo_infinite')
    rank = (me.get('kills', 0), me.get('hp', 100), -me.get('deaths', 0))
    leading = all(rank > (e.get('kills', 0), e.get('hp', 100), -e.get('deaths', 0)) or
                  (rank == (e.get('kills', 0), e.get('hp', 100), -e.get('deaths', 0)) and me['id'] < e['id']) for e in foes)
    if fort:
        ahead = all(rank >= (e.get('kills', 0), e.get('hp', 100), -e.get('deaths', 0)) for e in foes)
    else:
        ahead = leading and (me.get('kills', 0) > 0 or left < 25)
    dry = not infinite and ammo == 0
    defend = dry or ahead
    targeted = bool(fort and fort.get('aim_target_id') == me['id'])
    fort_danger = False
    for b in state.get('bullets', ()):
        if b.get('owner_id') != 'FORT':
            continue
        bx, by, vx, vy = (b.get(k, 0) for k in ('x', 'y', 'vx', 'vy'))
        v2 = vx*vx+vy*vy
        if not v2:
            continue
        rx, ry = x-bx, y-by
        t = min(1.25, max(0., (rx*vx+ry*vy)/v2))
        if math.hypot(rx-vx*t, ry-vy*t) < 42+speed*1.25:
            fort_danger = True
            break
    alert = targeted or fort_danger
    urgency = min(4., .28/max(.05, (fort or {}).get('cooldown_duration') or .28))
    desired = 84 if lateral > speed*.45 or target.get('ammo') == 0 else 155
    if len(foes)>2:
        desired += 35
    if not ahead and left < 18:
        desired = min(desired, 125)
    navkey = (target['id'], defend, alert)
    if _mem['nav'] != navkey or frame >= _mem['replan']:
        _mem['waypoint'] = _waypoint(x, y, target, foes, fort, walls, defend, desired, alert)
        _mem['nav'] = navkey
        _mem['replan'] = frame+max(2, round((.42 if alert else .65)/dt))
    gx, gy = _mem['waypoint']
    direct = visible and _ray(x, y, target['x']-x, target['y']-y, walls, 16) >= 1
    if not defend and direct:
        gx, gy = target['x'], target['y']
    middle = min(8, max(1, round(.18/dt)))
    tail = min(28, max(1, round(((.62+.13*urgency) if alert else .38)/dt)))
    horizon = (1+middle+tail)*dt
    threats = _threats(state, me, foes, fort, walls, horizon, speed, shot)
    local = tuple(v for v in walls if v[0]-speed*horizon-30 <= x <= v[2]+speed*horizon+30
                  and v[1]-speed*horizon-30 <= y <= v[3]+speed*horizon+30)
    crossfire = [e for e in foes if e['distance'] < 360 and e.get('ammo') != 0
                 and (e is not target or defend)]
    nearest = min(e['distance'] for e in foes)
    nearby = [e for e in foes if e['distance'] < 90+2*speed*horizon]
    if fort and math.hypot(fort['x']-x, fort['y']-y)<100+speed*horizon:
        nearby.append(fort)
    gap0 = _clearance(x, y, walls, w, h)
    if alert:
        fx, fy = x-fort['x'], y-fort['y']
        fd0 = max(1., math.hypot(fx, fy))
        tangx, tangy = -fy/fd0, fx/fd0
        oldx, oldy = _MOVES.get(me.get('last_action'), (0, 0))
        previous_tangent = oldx*tangx + oldy*tangy
    best, move = -math.inf, 'STAY'
    for name, (ux, uy) in _MOVES.items():
        px, py, t = x, y, 0.
        bullet_costs = [0.]*len(threats)
        body_cost = 0.
        for stage, n in enumerate((1, middle, tail)):
            nx, ny = _advance(px, py, ux*speed*dt, uy*speed*dt, n, local, w, h)
            if stage == 1:
                mx, my = nx, ny
            end = t+n*dt
            for i, b in enumerate(threats):
                bullet_costs[i] = max(bullet_costs[i], _danger(b, px, py, nx, ny, t, end, dt))
            for e in nearby:
                isfort = e is fort
                _, _, vx, vy = _mem['tracks'].get(e['id'], (0, 0, 0, 0))
                rx, ry = px-e['x']-vx*t, py-e['y']-vy*t
                dx, dy = nx-px-vx*(end-t), ny-py-vy*(end-t)
                div = dx*dx+dy*dy
                q = min(1., max(0., -(rx*dx+ry*dy)/div)) if div else 0.
                gap = max(abs(rx+q*dx), abs(ry+q*dy))-(40 if isfort else 30)
                collision = max(0., 15-gap)*8 + max(0., 2-gap)*30
                body_cost = max(body_cost, collision/(.4+t+q*(end-t)))
            px, py, t = nx, ny, end
        gap = _clearance(px, py, walls, w, h)
        score = -sum(bullet_costs)-body_cost
        score -= max(0., _mem['band']+4-gap)*2.6
        if me.get('wall_touching'):
            score += min(40., gap-gap0)*1.8
        score += min(gap, 55)*.11
        if defend or not direct:
            start_dist = math.hypot(gx-x, gy-y)
            progress = start_dist-math.hypot(gx-px, gy-py)
            early = start_dist-math.hypot(gx-mx, gy-my)
            score += max(progress, early)*.85 + early*(.25 if defend else .65)
            if not defend and not visible and me.get('idle_seconds', 0) > .7:
                score += min(30., early)*.9
        else:
            d = math.hypot(target['x']-px, target['y']-py)
            score -= abs(d-desired)*.38
            sight = _ray(px, py, target['x']-px, target['y']-py, walls, 3)>=1
            score -= 18*(not sight)
        if nearest < 140 or defend:
            future = min(math.hypot(e['x']-px, e['y']-py) for e in foes)
            safe_range = 200. if defend else 105.
            score += (min(safe_range, future)-min(safe_range, nearest))*(.75 if defend else .4)
        for e in crossfire:
            dx, dy = e['x']-px, e['y']-py
            dist = math.hypot(dx, dy)
            if dist < 265 and _ray(px, py, dx, dy, walls, 3) >= 1:
                score -= (265-dist)*.48
        for e in nearby:
            d = e.get('distance', 999.)
            if e is fort or e.get('ammo') == 0 or d >= 170 or d < 1:
                continue
            side = abs((px-x)*(e['y']-y)-(py-y)*(e['x']-x))/d
            score += min(44., side)*.8*(1-d/190)
            if d < 112:
                future = math.hypot(e['x']-px, e['y']-py)
                score -= max(0., 112-future)*.72
        if fort:
            fd = math.hypot(fort['x']-px, fort['y']-py)
            score -= max(0., 250-fd)*1.55
            if targeted:
                score -= max(0., 325-fd)*.85
            if alert:
                tangent = (px-x)*tangx + (py-y)*tangy
                score += abs(tangent)*(1.05+.22*urgency) + tangent*previous_tangent*.42
                score += min(92, px, py, w-px, h-py)*(.52+.08*urgency) + min(gap, 64)*.35
                if targeted and fort.get('cooldown_ready'):
                    score -= 3.*(name == 'STAY')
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
            if _ray(sx, sy, dx, dy, walls, 3) < 1:
                continue
            if fort:
                fx, fy = fort['x'], fort['y']
                if _ray(sx, sy, dx, dy, ((fx-27, fy-27, fx+27, fy+27), ), 0) < 1:
                    continue
            minimum = .14 if infinite else (.38 if ammo > 8 else .55)
            if e.get('hp', 100) <= 25:
                minimum = min(minimum, .20)
            if not ahead and left < 18:
                minimum *= .60
            if left < 8:
                minimum *= .45
            if quality >= minimum:
                choices.append((pick+quality*55, e['id']))
        if choices:
            shoot = max(choices)[1]
    return {"move":move, "fire":shoot is not None, "target_id":shoot}

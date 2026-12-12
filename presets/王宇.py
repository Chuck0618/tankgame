"""Phantom V1: bounded predictive controller for Chuck0618/tankgame."""
import math

D = {'STAY':(0,0),'N':(0,-1),'NE':(.70710678,-.70710678),'E':(1,0),'SE':(.70710678,.70710678),'S':(0,1),'SW':(-.70710678,.70710678),'W':(-1,0),'NW':(-.70710678,-.70710678)}
DT=.05
STEP=6.25
SPEED=340.

def rect_hit(x,y,dx,dy,r):
    lo,hi=0.,1.
    for p,v,a,b in ((x,dx,r[0],r[2]),(y,dy,r[1],r[3])):
        if abs(v)<1e-9:
            if p<a or p>b: return None
        else:
            u,w=sorted(((a-p)/v,(b-p)/v))
            lo=max(lo,u); hi=min(hi,w)
            if lo>hi: return None
    return lo

def decide(state:dict)->dict:
    fallback={'move':'STAY','fire':False,'target_id':None}
    me=state.get('me') or {}
    if not me.get('alive',False): return fallback
    if 'x' not in me or 'y' not in me: return fallback
    enemies=[e for e in state.get('enemies',[]) if e.get('alive') and e.get('id') and 'x' in e and 'y' in e]
    players=[e for e in enemies if not e.get('fortress') and e['id']!='FORT']
    if not players: return fallback
    x,y=me['x'],me['y']; W=state.get('map_width',960); H=state.get('map_height',600)
    walls=[(w['x'],w['y'],w['x']+w['w'],w['y']+w['h']) for w in state.get('walls',[]) if all(k in w for k in ('x','y','w','h'))]
    def expand(r,k): return (r[0]-k,r[1]-k,r[2]+k,r[3]+k)
    body=[expand(r,15) for r in walls]; bw=[expand(r,3) for r in walls]
    def blocked(a,b): return a<15 or b<15 or a>W-15 or b>H-15 or any(r[0]<a<r[2] and r[1]<b<r[3] for r in body)
    def advance(a,b,d):
        u,v=D.get(d,(0,0)); u*=STEP; v*=STEP
        if not blocked(a+u,b+v): return a+u,b+v
        if u and not blocked(a+u,b): return a+u,b
        if v and not blocked(a,b+v): return a,b+v
        return a,b
    def clearance(a,b):
        return min(a-15,b-15,W-15-a,H-15-b,*[max(r[0]-a,a-r[2],r[1]-b,b-r[3]) for r in body])
    def los(a,b,c,d):
        return not any(rect_hit(a,b,c-a,d-b,r) is not None for r in bw)
    # Predict continuation of each opponent's last observed movement.
    pred={}
    for e in enemies:
        a,b=e['x'],e['y']; path=[(a,b)]
        for _ in range(14):
            a,b=advance(a,b,'STAY' if e.get('fortress') or e['id']=='FORT' else e.get('last_action','STAY')); path.append((a,b))
        pred[e['id']]=path
    # Precompute time at which each incoming bullet reaches a wall or map edge.
    bullets=[]
    for q in state.get('bullets',[]):
        if q.get('owner_id')==me.get('id') or not all(k in q for k in ('x','y','vx','vy')): continue
        a,b,u,v=q['x'],q['y'],q['vx'],q['vy']; horizon=.65
        if math.hypot(a-x,b-y)>math.hypot(u,v)*horizon+125*horizon+40: continue
        end=horizon
        if not q.get('ignore_walls'):
            for r in bw:
                z=rect_hit(a,b,u*horizon,v*horizon,r)
                if z is not None: end=min(end,z*horizon)
        bullets.append((a,b,u,v,end))
    hp=me.get('hp',100); ammo=me.get('ammo'); unlimited=me.get('ammo_infinite',ammo is None)
    ready=me.get('cooldown_ready',False) and (unlimited or ammo is None or ammo>0)
    time=state.get('time_left',90); kills=me.get('kills',0)
    leader=max((e.get('kills',0),e.get('hp',100)) for e in players)
    ahead=(kills,hp)>leader
    fort=next((e for e in enemies if e.get('fortress') or e['id']=='FORT'),None)
    nearest=min(players,key=lambda e:math.hypot(e['x']-x,e['y']-y))
    # Global navigation: choose a visible waypoint near obstacle corners if necessary.
    target=min(players,key=lambda e:math.hypot(e['x']-x,e['y']-y)+.45*e.get('hp',100)+ (0 if los(x,y,e['x'],e['y']) else 60))
    tx,ty=target['x'],target['y']
    goal=(tx,ty)
    def walkable(a,b,c,d):
        return not blocked(c,d) and not any(rect_hit(a,b,c-a,d-b,expand(r,19)) is not None for r in walls)
    if not los(x,y,tx,ty):
        nodes=[(x,y),(tx,ty)]
        for l,t,r,b in walls:
            for a,c in ((l-23,t-23),(l-23,b+23),(r+23,t-23),(r+23,b+23)):
                if not blocked(a,c): nodes.append((a,c))
        # Dense Dijkstra, bounded by 42 nodes on default maps.
        nodes=nodes[:50]; n=len(nodes); dist=[float('inf')]*n; first=[0]*n; dist[0]=0.; seen=set()
        for _ in range(n):
            i=min((j for j in range(n) if j not in seen),key=lambda j:dist[j],default=None)
            if i is None or not math.isfinite(dist[i]): break
            if i==1: goal=nodes[first[i]]; break
            seen.add(i); a,b=nodes[i]
            for j,(c,d) in enumerate(nodes):
                if j in seen or not walkable(a,b,c,d): continue
                z=dist[i]+math.hypot(a-c,b-d)
                if z<dist[j]: dist[j]=z; first[j]=j if i==0 else first[i]
    def shot(a,b):
        best=(-1.,None)
        for e in players:
            c,d=e['x'],e['y']; dx,dy=c-a,d-b; distance=math.hypot(dx,dy)
            if distance<35 or not los(a,b,c,d): continue
            ux,uy=dx/distance,dy/distance
            # Engine aims at current target position, not a chosen intercept.
            # Evaluate plausible target continuations and turns over flight time.
            flight=max(0.,(distance-22)/SPEED); k=min(14,round(flight/DT)); p=pred[e['id']][k]
            options=[(p[0],p[1],.55),(c,d,.20)]
            for direction in ('N','S','E','W','NE','NW','SE','SW'):
                aa,bb=c,d
                for _ in range(k): aa,bb=advance(aa,bb,direction)
                options.append((aa,bb,.25/8))
            prob=0.
            for aa,bb,weight in options:
                rx,ry=aa-a,bb-b; along=rx*ux+ry*uy; cross=abs(rx*uy-ry*ux)
                if along>18:
                    prob+=weight*max(0.,1-cross/30.)
            if distance>260: prob*=max(.25,1-(distance-260)/650)
            # Reject shots likely intercepted by a different tank or wall.
            value=prob*(1.5 if e.get('hp',100)<=25 else 1.05 if e.get('hp',100)<=50 else .85)
            value*=1+.08*e.get('kills',0)
            if value>best[0]: best=(value,e['id'])
        return best
    best=(-float('inf'),'STAY',False,None)
    for move in D:
        a,b=x,y; cost=0.; hit_ids=set(); path=[]
        for k in range(1,11):
            prev=(a,b); a,b=advance(a,b,move); path.append((a,b)); t=k*DT
            if k<=4 and move!='STAY' and math.hypot(a-prev[0],b-prev[1])<.5: cost+=2.5
            cl=clearance(a,b)
            if cl<2.1: cost+=3.0 if me.get('wall_touching') else 1.4
            elif cl<6: cost+=.17
            for e in enemies:
                c,d=pred[e['id']][k]; r=40 if e.get('fortress') or e['id']=='FORT' else 30
                gap=max(abs(a-c),abs(b-d))
                now=max(abs(a-e['x']),abs(b-e['y']))
                # Collision is lethal; also guard against sudden enemy turns.
                worst=max(abs(a-e['x']),abs(b-e['y']))-STEP*k
                if gap<r+2: cost+=300/(1+.4*k)
                if worst<r+3 and now<r+55: cost+=35/(1+.35*k)
                elif gap<r+35: cost+=.9*(r+35-gap)/35
            for i,(c,d,u,v,end) in enumerate(bullets):
                if i in hit_ids or end<(k-1)*DT: continue
                endt=min(t,end); start=(k-1)*DT
                bx,by=c+u*start,d+v*start
                frac=(endt-start)/DT
                # Tank has already moved when the engine advances bullets.
                z=rect_hit(bx,by,u*DT*frac,v*DT*frac,(a-19,b-19,a+19,b+19))
                if z is not None:
                    cost+=(95 if hp<=25 else 55)/(1+.14*k); hit_ids.add(i)
                else:
                    gap=math.hypot(c+u*endt-a,d+v*endt-b)
                    if gap<38: cost+=1.2*(38-gap)/38
        a1,b1=path[0]; a,b=path[-1]
        # Tactical spacing: do not rush into the lethal contact zone.
        near=min(math.hypot(a-e['x'],b-e['y']) for e in players)
        desired=105 if (not ahead or time>25) else 180
        if hp<=25: desired+=35
        if ammo==0 and not unlimited: desired=250
        if near<desired: cost+=(desired-near)*.13
        elif not ahead or time>30: cost+=(near-desired)*.025
        progress=math.hypot(x-goal[0],y-goal[1])-math.hypot(a-goal[0],b-goal[1])
        if near>desired and (not ahead or time>30) and (unlimited or ammo!=0): cost-=progress*.07
        # Prefer firing lanes while avoiding exposure to many nearby opponents.
        for e in players:
            distance=math.hypot(a-e['x'],b-e['y'])
            if distance<230 and los(a,b,e['x'],e['y']): cost+=.8*(230-distance)/230
        if move=='STAY': cost+=1.8 if fort else .65
        if fort and fort.get('aim_target_id')==me.get('id'):
            ang=math.atan2(y-fort['y'],x-fort['x']); dx,dy=a-x,b-y
            cost-=.045*abs(-math.sin(ang)*dx+math.cos(ang)*dy)
        value,tid=shot(a1,b1) if ready else (-1,None)
        threshold=.29 if unlimited else .43
        if ammo is not None and ammo<=6 and not unlimited: threshold+=.10
        if fort: threshold-=.12
        if time<12 and not ahead: threshold-=.13
        fire=bool(tid and value>=threshold)
        if fire: cost-=6.0*value
        if move==me.get('last_action'): cost-=.15
        score=-cost
        if score>best[0]: best=(score,move,fire,tid if fire else None)
    return {'move':best[1],'fire':best[2],'target_id':best[3]}
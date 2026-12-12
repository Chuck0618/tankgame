"""Phantom Lite: bounded local controller for Chuck0618/tankgame.
Uses only visible state, no I/O, no global search. Default engine physics.
"""
import math

D = [('N',0,-1),('NE',.70710678,-.70710678),('E',1,0),('SE',.70710678,.70710678),('S',0,1),('SW',-.70710678,.70710678),('W',-1,0),('NW',-.70710678,-.70710678),('STAY',0,0)]
V = {n:(u*125,v*125) for n,u,v in D}
SAFE = {'move':'STAY','fire':False,'target_id':None}

def entry(x,y,u,v,r,limit):
    """First time a moving point enters an axis-aligned rectangle."""
    lo,hi=0.,limit
    for p,s,a,b in ((x,u,r[0],r[2]),(y,v,r[1],r[3])):
        if abs(s)<1e-8:
            if p<a or p>b:return None
        else:
            a,b=(a-p)/s,(b-p)/s
            if a>b:a,b=b,a
            lo=max(lo,a);hi=min(hi,b)
            if lo>hi:return None
    return lo

def decide(state:dict)->dict:
    me=state.get('me') or {}
    if not me.get('alive') or 'x' not in me or 'y' not in me:return SAFE.copy()
    x,y=me['x'],me['y']; W=state.get('map_width',960); H=state.get('map_height',600)
    enemies=[]; players=[]
    for e in state.get('enemies',[]):
        if not e.get('alive') or not e.get('id') or 'x' not in e or 'y' not in e:continue
        a,b=e['x'],e['y']; fort=e.get('fortress') or e['id']=='FORT'
        u,v=(0,0) if fort else V.get(e.get('last_action'),(0,0))
        d=e.get('distance',math.hypot(a-x,b-y))
        item=(e,a,b,u,v,d,fort);enemies.append(item)
        if not fort:players.append(item)
    if not players:return SAFE.copy()
    walls=[(w['x'],w['y'],w['x']+w['w'],w['y']+w['h']) for w in state.get('walls',[]) if all(k in w for k in ('x','y','w','h'))]
    body=[(a-15,b-15,c+15,d+15) for a,b,c,d in walls]
    bw=[(a-3,b-3,c+3,d+3) for a,b,c,d in walls]
    def blocked(a,b):
        if a<15 or b<15 or a>W-15 or b>H-15:return True
        return any(l<a<r and t<b<s for l,t,r,s in body)
    def clearance(a,b):
        gap=min(a-15,b-15,W-15-a,H-15-b)
        for l,t,r,s in body:gap=min(gap,max(l-a,a-r,t-b,b-s))
        return gap
    def los(a,b,c,d):
        return not any(entry(a,b,c-a,d-b,r,1.) is not None for r in bw)
    hp=me.get('hp',100); kills=me.get('kills',0); time=state.get('time_left',90)
    ammo=me.get('ammo'); armed=me.get('ammo_infinite',ammo is None) or ammo is None or ammo>0
    ready=armed and me.get('cooldown_ready',False)
    ahead=(kills,hp)>max((e.get('kills',0),e.get('hp',100)) for e,*_ in players)
    fort=any(z[-1] for z in enemies)
    # One target scan, one local detour, no all-pairs graph search.
    target=min(players,key=lambda z:z[5]+.6*z[0].get('hp',100)-22*z[0].get('kills',0)+(0 if los(x,y,z[1],z[2]) else 65))
    e,tx,ty,_,_,dist,_=target
    desired=145 if armed else 350
    if ahead and not fort:desired=260 if time>12 else 390
    elif time<15 and armed:desired=85
    if hp<=25:desired+=35
    if fort and armed:desired=min(desired,175)
    goalx,goaly=tx,ty
    # If direct approach is blocked, choose a nearby visible corner of the first obstacle.
    if armed and dist>desired and not los(x,y,tx,ty):
        best=1e30
        for r in body:
            if entry(x,y,tx-x,ty-y,r,1.) is None:continue
            l,t,h,b=r
            for a,c in ((l-8,t-8),(l-8,b+8),(h+8,t-8),(h+8,b+8)):
                if blocked(a,c):continue
                if any(entry(x,y,a-x,c-y,q,1.) is not None for q in body):continue
                val=math.hypot(a-x,c-y)+math.hypot(tx-a,ty-c)
                if val<best:best=val;goalx,goaly=a,c
            break
    # Pre-filter by reachable distance; cap candidate bullets by arrival time.
    incoming=[]
    for q in state.get('bullets',[]):
        if q.get('owner_id')==me.get('id'):continue
        if not all(k in q for k in ('x','y','vx','vy')):continue
        a,b,u,v=q['x'],q['y'],q['vx'],q['vy']; rx,ry=a-x,b-y
        if abs(rx)>245 or abs(ry)>245:continue
        speed2=u*u+v*v
        if speed2<1:continue
        closest=-(rx*u+ry*v)/speed2
        if closest<-.09 or closest>.6:continue
        if (rx+u*max(0,closest))**2+(ry+v*max(0,closest))**2>100**2:continue
        incoming.append((max(0,closest),a,b,u,v,q.get('ignore_walls',False)))
    incoming.sort(key=lambda z:z[0]); threats=[]
    for _,a,b,u,v,ignore in incoming[:24]:
        end=.35
        if not ignore:
            for r in bw:
                z=entry(a,b,u,v,r,end)
                if z is not None:end=z
        if end>0:threats.append((a,b,u,v,end))
    best=-1e30; choice='STAY'; px,py=x,y
    for name,ux,uy in D:
        dx,dy=ux*6.25,uy*6.25
        a,b=x+dx,y+dy
        if blocked(a,b):
            if dx and not blocked(a,y):b=y
            elif dy and not blocked(x,b):a=x
            else:a,b=x,y
        vx,vy=(a-x)*20,(b-y)*20
        # Three cheap checkpoints, matching immediate engine move and future local path.
        c,d=a+vx*.2,b+vy*.2
        if blocked(c,d) or any(entry(a,b,c-a,d-b,r,1.) is not None for r in body):c,d=a,b
        cvx,cvy=(c-a)*5,(d-b)*5
        gap=clearance(a,b); future=clearance(c,d)
        score=-2.4*max(0,6-gap)-.8*max(0,5-future)
        if me.get('wall_touching'):score+=min(12,gap)*1.3
        if name!='STAY' and a==x and b==y:score-=8
        if name=='STAY':score-=1.3
        # Prioritize actual collision risk over positional gains.
        for ee,ex,ey,eu,ev,ed,isfort in enemies:
            if ed>170:continue
            radius=40 if isfort else 30
            # Robust one-tick bound for any possible enemy direction.
            sep=max(abs(a-ex),abs(b-ey))
            if sep<radius+6.3:score-=900*(radius+6.3-sep+1)
            pred=max(abs(c-ex-eu*.25),abs(d-ey-ev*.25))
            score-=4*max(0,radius+20-pred)
            if isfort:score-=1.2*max(0,115-math.hypot(c-ex,d-ey))
        for bx,by,bu,bv,end in threats:
            # Exact relative slab intersection, with immediate post-move hitbox.
            hit=entry(bx-a,by-b,bu,bv,(-18,-18,18,18),min(.05,end))
            if hit is not None:score-=1200 if hp<=25 else 340
            if end>.05:
                rx,ry=bx+bu*.05-a,by+bv*.05-b
                ru,rv=bu-cvx,bv-cvy
                hit=entry(rx,ry,ru,rv,(-21,-21,21,21),min(.2,end-.05))
                if hit is not None:score-=150/(1+5*hit)
                vv=ru*ru+rv*rv
                t=max(0,min(.2,end-.05,-(rx*ru+ry*rv)/max(1,vv)))
                score-=.8*max(0,32-math.hypot(rx+ru*t,ry+rv*t))
        nd=math.hypot(c-tx,d-ty)
        score+=.38*(abs(dist-desired)-abs(nd-desired))
        if (goalx,goaly)!=(tx,ty):score+=.65*(math.hypot(x-goalx,y-goaly)-math.hypot(c-goalx,d-goaly))
        # Sideways motion against visible opponents; deterministic periodic direction variation.
        if dist>1 and armed:
            side=(vx*(ty-y)-vy*(tx-x))/(125*dist)
            phase=(int(state.get('frame_id',0))//23+sum(map(ord,str(me.get('id','')))))%2
            score+=(2.2 if phase else -2.2)*side
        if name==me.get('last_action'):score+=.8
        if score>best:best=score;choice=name;px,py=a,b
    # Only evaluate shooting once, after selecting movement.
    shot=None; value=-1e30
    if ready:
        for e,a,b,u,v,_,_ in players:
            dx,dy=a-px,b-py; dis=math.hypot(dx,dy)
            if dis<30 or not los(px,py,a,b):continue
            flight=max(0,(dis-22)/340)
            lateral=abs(dx*v-dy*u)/max(1,dis)
            prob=1/(1+(lateral*flight/24)**2)
            if e.get('wall_touching') or e.get('last_action')=='STAY':prob=max(prob,.75)
            prob*=1/(1+max(0,dis-100)/240)
            need=math.ceil(e.get('hp',100)/25)
            merit=prob*(1.0+(.8 if need==1 else .3/need)+.12*e.get('kills',0))
            threshold=.30 if fort or time<12 or me.get('ammo_infinite') else .48
            if ammo is not None and ammo<=5 and not fort and time>12:threshold+=.12
            if prob>=threshold and merit>value:value=merit;shot=e['id']
    return {'move':choice,'fire':shot is not None,'target_id':shot}
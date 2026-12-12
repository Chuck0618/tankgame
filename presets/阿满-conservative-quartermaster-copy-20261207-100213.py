"""Tank Arena v4.1 Stalemate-Breaker (Web <=20KB)."""
import heapq
from math import atan2,ceil,cos,floor,hypot,pi,sin,sqrt
C=sqrt(.5)
E=('N','NE','E','SE','S','SW','W','NW')
H=(('STAY',0.,0.),('N',0.,-1.),('NE',C,-C),('E',1.,0.),('SE',C,C),('S',0.,1.),('SW',-C,C),('W',-1.,0.),('NW',-C,-C))
J={m:(x,y)for m,x,y in H}
L={d:(E[(i-2)%8],E[(i+2)%8],E[(i-1)%8],E[(i+1)%8])for i,d in enumerate(E)}
L['STAY']=('N','E','S','W')
F={}
A=1000000000000.
def G(x,y,S,T,P,U=1.):
 Q,R=(0.,U)
 for p,v,a,b in((x,S,P[0],P[2]),(y,T,P[1],P[3])):
  if abs(v)<1e-10:
   if p<a or p>b:
    return A
  else:
   t,u=((a-p)/v,(b-p)/v)
   if t>u:t,u=(u,t)
   if t>Q:Q=t
   if u<R:R=u
   if Q>R:return A
 return Q
def f(x,y,a,b,P):
 Q,R=(a-x,b-y)
 return all((G(x,y,Q,R,r)>1. for r in P))
def D(x,y,P,w,h):
 if x<15. or y<15. or x>w-15. or(y>h-15.):return True
 return any((r[0]<x<r[2]and r[1]<y<r[3]for r in P))
def B(x,y,P,Q,R,w,h):
 if not D(x+P,y+Q,R,w,h):return(x+P,y+Q)
 if P and(not D(x+P,y,R,w,h)):return(x+P,y)
 if Q and(not D(x,y+Q,R,w,h)):return(x,y+Q)
 return(x,y)
def o(x,y,P,w,h):
 d=min(x,y,w-x,h-y)
 for a,b,c,e in P:
  d=min(d,max(a-x,x-c,b-y,y-e))
 return d
def I(P,r):
 return[(a-r,b-r,c+r,d+r)for a,b,c,d in P]
def l(t):
 P=str(t . get('id','T99'))
 Q=int(P[1:])if P[:1]=='T'and P[1:]. isdigit()else 99
 return(t . get('kills',0),t . get('hp',0),-t . get('deaths',0),-Q)
def O(U,w,h,P,Q):
 R=I(U,Q)
 if P:R . append((P['x']-48.,P['y']-48.,P['x']+48.,P['y']+48.))
 S=[]
 for a,b,c,d in R:
  for x,y in((a-1.,b-1.),(a-1.,d+1.),(c+1.,b-1.),(c+1.,d+1.)):
   if Q<x<w-Q and Q<y<h-Q:
    if not any((u<x<r and v<y<z for u,v,r,z in R)):S . append((x,y))
 T=[[]for _ in S]
 for i,(x,y)in enumerate(S):
  for j in range(i):
   a,b=S[j]
   if f(x,y,a,b,R):
    d=hypot(x-a,y-b)
    T[i]. append((j,d))
    T[j]. append((i,d))
 return(R,S,T)
def N(x,y,Q,R,Y):
 T,U,Z=Y
 if f(x,y,Q,R,T):return(Q,R)
 n=len(U)
 P,S=([A]*n,[])
 for i,(a,b)in enumerate(U):
  if f(a,b,Q,R,T):
   P[i]=hypot(Q-a,R-b)
   heapq . heappush(S,(P[i],i))
 while S:
  c,i=heapq . heappop(S)
  if c!=P[i]:continue
  for j,ln in Z[i]:
   V=c+ln
   if V<P[j]:
    P[j]=V
    heapq . heappush(S,(V,j))
 X,W=(A,(Q,R))
 for i,(a,b)in enumerate(U):
  c=P[i]+hypot(x-a,y-b)
  if c<X and f(x,y,a,b,T):X,W=(c,(a,b))
 return W
def K(x,y,W,vx,vy,ac,ar,am,ad,ae,T,P,an,af,ag,w,h):
 aa=W is T
 R,S=(float(W['x']),float(W['y']))
 if not aa and l(W)[3]>l(af)[3]:R,S=B(R,S,vx*P,vy*P,ad,w,h)
 dx,dy=(R-x,S-y)
 d=hypot(dx,dy)
 if d<1.:return(0.,0.)
 X,Y=(dx/d,dy/d)
 Z,my=(x+X*22.,y+Y*22.)
 if not(0.<=Z<=w and 0.<=my<=h):return(0.,0.)
 if not f(Z,my,R,S,am):return(0.,0.)
 if T and(not aa)and(G(Z,my,R-Z,S-my,(T['x']-27.,T['y']-27.,T['x']+27.,T['y']+27.))<=1.):return(0.,0.)
 ao=27. if aa else 18.
 ap=max(0.,d-22.-ao/max(abs(X),abs(Y)))
 Q=ap/max(1.,ac-vx*X-vy*Y)
 if Q>max(P,an)+.002:return(0.,Q)
 if aa:return(.99,Q)
 aq=min(22,max(1,ceil((Q+P)/P)))
 tx,ty=(R,S)
 if l(W)[3]<l(af)[3]:tx,ty=B(tx,ty,vx*P,vy*P,ad,w,h)
 U,V=(X*ac,Y*ac)
 ab=A
 for k in range(aq):
  if k>0:tx,ty=B(tx,ty,vx*P,vy*P,ad,w,h)
  t0=k*P
  rx,ry=(Z+U*t0-tx,my+V*t0-ty)
  at=G(rx,ry,U,V,(-17.5,-17.5,17.5,17.5),P)
  if at<=P:
   ab=0.
   break
  ct=max(0.,min(P,-(rx*U+ry*V)/max(1.,U*U+V*V)))
  aj=max(abs(rx+U*ct),abs(ry+V*ct))
  if aj<ab:ab=aj
 q=max(0.,1.-max(0.,ab-11.5)/(21.+11.*Q))
 q/=1.+(.48+.75*ag)*Q*Q
 ak,al=(-Y*26.,X*26.)
 ah=o(R+ak,S+al,ae,w,h)<17.5
 ai=o(R-ak,S-al,ae,w,h)<17.5
 if ah and ai and(d<260.):q=max(q,.88/(1.+.35*Q))
 elif(ah or ai)and d<210.:
  q=min(1.,q+.18/(1.+.5*Q))
 if d<108.+18.*(1.-ag):q=max(q,min(.96,.74*(120.-d)/55.))
 return(min(1.,q),Q)
def M(T,ao,ap,aq,ar,aB,w,h,Q,au,ah,av,ai,aw,x,y,me):
 Z=len(T)
 P=ae=aj=0.
 for k,(V,W)in enumerate(T):
  t=(k+1)*Q
  cl=o(V,W,aq,w,h)
  if k==0 and cl<=ai+.5:P+=52.+(ai+.5-cl)*28.
  P+=max(0.,av-cl)**2*.65/Z
  for e,ax in ap:
   X,Y=ax[k]
   af=max(abs(V-X),abs(W-Y))
   aa=40. if e . get('fortress')else 30.
   if af<aa+2.:
    P+=50000./(1.+4.*t)
    if k==0:
     ae+=1.
   elif af<aa+22.:
    P+=(aa+22.-af)*6./Z
   if k==0 and(not e . get('fortress')):
    if max(abs(V-e['x']),abs(W-e['y']))<aa+au*Q+1.:
     P+=12000.
     ae+=.2
 ak=False
 for _,bx,by,R,S,U,al,wt,am in ao:
  if am:
   e,ay,an=am
   az,aA=aw . get(e['id'],(0.,0.))
   if e . get('fortress'):
    X,Y=(e['x'],e['y'])
    sx,sy=T[min(Z-1,an)]
   else:
    X,Y=B(e['x'],e['y'],az*Q,aA*Q,ar,w,h)
    sx,sy=T[min(Z-1,an)]if l(e)[3]<l(me)[3]else(x,y)
   ab=atan2(sy-Y,sx-X)+ay
   R,S=(cos(ab)*ah,sin(ab)*ah)
   mz=34. if e . get('fortress')else 22.
   bx,by=(X+cos(ab)*mz,Y+sin(ab)*mz)
  ac,ad=(A,A)
  for k,(V,W)in enumerate(T):
   ks=k*Q
   if ks>=al:break
   ke=min(al,ks+Q)
   if ke<=U:continue
   s0=ks if ks>U else U
   ag=ke-s0
   rx,ry=(bx+R*(s0-U)-V,by+S*(s0-U)-W)
   at=G(rx,ry,R,S,(-19.,-19.,19.,19.),ag)
   if at<=ag:
    ac=s0+at
    break
   ct=max(0.,min(ag,-(rx*R+ry*S)/max(1.,R*R+S*S)))
   ad=min(ad,max(abs(rx+R*ct),abs(ry+S*ct)))
  if ac<A:
   P+=wt*7200./(1.+5.*ac)
   if ac<=Q:
    aj+=wt
   elif wt>=.95:
    ak=True
  elif ad<28.:
   P+=wt*(28.-ad)*1.6
 return(P,ae,aj,ak)
def decide(state:dict)->dict:
 bn={'move':'STAY','fire':False,'target_id':None}
 R=state . get('me')or{}
 if not R . get('alive')or not{'id','x','y'}<=R . keys():return bn
 V=[e for e in state . get('enemies',())if e . get('alive')and e . get('id')and(not e . get('fortress'))]
 Q=next((e for e in state . get('enemies',())if e . get('alive')and(e . get('fortress')or e . get('id')=='FORT')),None)
 w,h=(float(state . get('map_width',960)),float(state . get('map_height',600)))
 x,y=(float(R['x']),float(R['y']))
 Z=tuple(((float(s['x']),float(s['y']),float(s['x']+s['w']),float(s['y']+s['h']))for s in state . get('walls',())))
 ao,W=(int(state . get('frame_id',0)),float(state . get('time_left',90.)))
 bM=(R['id'],R . get('name',''))
 P=F . get(bM)
 bN=(w,h,Z,bool(Q),R['id'])
 if P is None or bN!=P['map']or ao<P['frame']or(W>P['left']+.01):
  if len(F)>=16:F . pop(next(iter(F)))
  P={'map':bN,'spd':125.,'dt':.05,'bspd':340.,'dmg':25,'cd':.55,'fcd':.28,'fturn':2.4,'fel':9.,'fang':None,'sb':set(),'pad':22.,'blo':15.,'bhi':165.,'prev':{},'evd':{},'snc':{},'rel':{},'frame':-1,'left':W,'turn':1 if l(R)[3]%2 else-1}
  F[bM]=P
 if ao==P['frame']and W==P['left']and('action'in P):return dict(P['action'])
 df,el=(ao-P['frame'],P['left']-W)
 if df>0 and el>.0001:P['dt']=max(.01,min(1.,el/df))
 U=P['dt']
 ar=state . get('bullets',())
 bu,bV=(set(),False)
 for b in ar:
  bw=b . get('id')
  if bw is not None:
   bu . add(bw)
   if b . get('owner_id')=='FORT'and bw not in P['sb']and(df>0):bV=True
  v=hypot(b . get('vx',0.),b . get('vy',0.))
  if v>15.:P['bspd']=v
 P['sb']=P['sb']|bu if len(P['sb'])<512 else bu
 if Q:
  if bV:
   if .04<=P['fel']<=5.5:P['fcd']=.65*P['fcd']+.35*P['fel']
   P['fel']=0.
  elif df>0:
   P['fel']+=df*U
  fa=Q . get('turret_angle')
  if fa is not None:
   if P['fang']is not None and df==1 and(not Q . get('turret_aligned')):
    da=abs((fa-P['fang']+pi)%(2.*pi)-pi)/U
    if .18<=da<=12.5:P['fturn']=max(P['fturn']*.6+da*.4,da*.95)
   P['fang']=fa
 cI,aA,bo=(P['prev'],{},[])
 for t in[R]+V:
  aj=t['id']
  S,T=(float(t['x']),float(t['y']))
  hp,sh=(t . get('hp',100),t . get('shots_fired',0))
  aC,cJ=(bool(t . get('cooldown_ready',True)),bool(t . get('wall_touching',False)))
  g=o(S,T,Z,w,h)
  if cJ:
   P['blo']=max(P['blo'],g)
  else:
   P['bhi']=min(P['bhi'],g)
  aH=cI . get(aj)
  vx=vy=0.
  if aH and el>.0001:
   vx,vy=((S-aH[0])/el,(T-aH[1])/el)
   ck,cm=J . get(t . get('last_action'),(0.,0.))
   if hypot(vx,vy)>1. and df==1:
    bI=[abs(vx/ck)]if ck and abs(vx)>.2 else[]
    if cm and abs(vy)>.2:bI . append(abs(vy/cm))
    if bI:bo . append(max(bI))
   bE=aH[2]-hp
   if 5<=bE<=100 and(not aH[4])and(bE<=60 or P['dmg']==25):P['dmg']=bE
   if aj!=R['id']and df==1:
    ap=P['evd']. get(aj,.22)
    for b in ar:
     if b . get('owner_id')in(aj,'FORT'):continue
     ah,ai=(b . get('vx',0.),b . get('vy',0.))
     aJ=ah*ah+ai*ai
     if aJ>1.:
      rx,ry=(S-b . get('x',0.),T-b . get('y',0.))
      tc=(rx*ah+ry*ai)/aJ
      if .02<=tc<=.68 and hypot(rx-ah*tc,ry-ai*tc)<72.:
       dg=abs(vx*ai-vy*ah)/sqrt(aJ)>P['spd']*.52
       ap=.78*ap+(.22 if dg else 0.)
       break
    P['evd'][aj]=ap
   bg=P['snc']. get(aj,9.)+(df*U if df>0 else 0.)
   bh=P['rel']. get(aj,False)
   if sh>aH[3]:
    bg,bh=(0.,not aC)
   elif bh and aC:
    if .08<=bg<=10.2:P['cd']=.65*P['cd']+.35*bg
    bh=False
   P['snc'][aj],P['rel'][aj]=(bg,bh)
  aA[aj]=(vx,vy)
 if bo:
  bz=max(bo)
  if 5.<bz<2000. and abs(bz-P['spd'])>3.:P['spd']=bz
 X,ae,aa=(P['spd'],P['bspd'],P['dmg'])
 bp=min(P['bhi'],P['blo']+.8)if P['blo']>15.05 else min(P['bhi'],18.2)
 bO=min(170.,max(22.,bp+3.2))
 if bO>P['pad']+.5:
  P['pad']=bO
  P . pop('graph',None)
 if'graph'not in P:
  P['graph']=O(Z,w,h,Q,P['pad'])
 af,am=(I(Z,15.),I(Z,3.))
 cA=o(x,y,Z,w,h)
 if not V:
  cK=any((b . get('owner_id')!=R['id']for b in ar))
  fc=bool(Q and hypot(Q['x']-x,Q['y']-y)<95.)
  if not cK and(not fc)and(not R . get('wall_touching')):return bn
  an,mv=(None,'STAY')
  for m1,ax,ay in H:
   S,T,tr=(x,y,[])
   for _ in range(8):
    S,T=B(S,T,ax*X*U,ay*X*U,af,w,h)
    tr . append((S,T))
   th=[(0.,b['x'],b['y'],b['vx'],b['vy'],0.,8.*U,1.,None)for b in ar if b . get('owner_id')!=R['id']and hypot(b . get('vx',0.),b . get('vy',0.))>1.]
   cQ=[(Q,[(Q['x'],Q['y'])]*8)]if fc else[]
   c,cl,im,_=M(tr,th,cQ,Z,af,Q,w,h,U,X,ae,P['pad'],bp,aA,x,y,R)
   ak=-c+(hypot(S-Q['x'],T-Q['y'])*2. if fc else 0.)
   if R . get('wall_touching'):ak+=o(S,T,Z,w,h)*8.
   sc=(-cl,-im,ak)
   if an is None or sc>an:an,mv=(sc,m1)
  return{'move':mv,'fire':False,'target_id':None}
 at=R . get('ammo')
 aW=bool(R . get('ammo_infinite')or at is None)
 aE=aW or at>0
 aK=aW or at>=floor(W/max(.15,P['cd']))+3
 bb,bc=(R . get('hp',100),R . get('kills',0))
 aX=len(V)==1
 aF=all((l(R)>l(e)for e in V))
 cB=bb<=max(aa,R . get('max_hp',100)*.32)
 bq=bool(Q and Q . get('aim_target_id')==R['id'])
 cC=[e for e in V if P['evd']. get(e['id'],.22)<.38 or e . get('ammo')==0 or e . get('hp',100)<=aa]
 aY=bool(cC)
 aZ=ceil(Q['hp']/max(1,aa))if Q else 9999
 br=bool(Q and aE and(Q['hp']<=aa*2)and(aW or at>=aZ)and(W>=aZ*P['cd']+.4))
 bP=bool(Q and aE and(Q['hp']<=625)and(aW or at>=aZ+8)and(W>=aZ*P['cd']+3.5))
 cD=bool(Q and Q['hp']<Q . get('max_hp',10000)-aa)
 ad=br or(bP and(cD or not aY or(not aF)or(W<56.)))
 if not aE:
  ag=True
 elif ad and bb>aa:
  ag=False
 elif aX:
  f0=V[0]
  ag=f0 . get('ammo')!=0 and aF and(bc>f0 . get('kills',0)or bb>f0 . get('hp',100)or W<18. or(bool(Q)and(not bP)))
 else:
  cV=max((e . get('kills',0)for e in V))+len(V)-1
  ag=bb<=aa and(not aK)or(aF and(bc>cV or W<15. or(not aY and(W<32. or bc>=2))))
 bt=aX and(not aK)and(not Q)and(V[0]. get('ammo')!=0)and(aF or W>32.)and(not ag)and(not ad)
 au=not ag and aE and(not ad)and(not bt)and(not aF)and(aX or not aY or W<38.)
 def cz(e):
  aB=e . get('hp',100)
  d=hypot(e['x']-x,e['y']-y)
  ap=P['evd']. get(e['id'],.22)
  cL=f(x,y,e['x'],e['y'],am)
  return d+.85*aB+(115. if ap>.48 and aY and(aB>aa)else 0.)-(95. if cL else 0.)-(135. if aB<=aa else 0.)-(120. if W<22. and l(e)>l(R)else 0.)-(35. if e . get('kills',0)>=max(1,bc)else 0.)-(16. if e['id']==P . get('target')else 0.)
 av=min(V,key=cz)
 tx,ty=(float(av['x']),float(av['y']))
 aM,aN=aA[av['id']]
 ba=max(1.,hypot(tx-x,ty-y))
 ux,uy=((tx-x)/ba,(ty-y)/ba)
 cE=abs(ux*aN-uy*aM)
 bQ=0. if av . get('cooldown_ready')else max(U,P['cd']-P['snc']. get(av['id'],9.))
 if ad and Q:
  ab=275.
 elif bt:
  ab=235.
 elif av . get('ammo')==0 and all((e . get('ammo')==0 or hypot(e['x']-x,e['y']-y)>260. for e in V)):
  ab=94.
 elif au:
  ab=96. if bQ>.2 else 124.
 else:
  ab=148. if cE<X*.45 else 112.
  if len(V)>=3:ab+=42.
  if cB:ab+=58.
  if(W<18. or aX)and(not aF)and aE:
   ab=min(ab,102.)
  if ag:ab=310.
 cF=f(x,y,tx,ty,am)
 bR='FORT_FARM'if ad else av['id']
 cG=ao-P . get('pfr',-100)>=8 or bR!=P . get('target')or ag!=P . get('protect')or(hypot(x-P . get('way',(x,y))[0],y-P . get('way',(x,y))[1])<18.)
 if cG:
  if ag:
   bF=[(x+ax*155.,y+ay*155.)for _,ax,ay in H[1:]]+P['graph'][1]
   bv,Y=(-A,(x,y))
   for a,b in bF:
    if o(a,b,Z,w,h)<P['pad']:continue
    if Q and max(abs(a-Q['x']),abs(b-Q['y']))<85.:continue
    if not f(x,y,a,b,P['graph'][0]):continue
    cW=min((hypot(a-e['x'],b-e['y'])for e in V))
    cX=sum((not f(a,b,e['x'],e['y'],am)for e in V))
    v=min(500.,cW)+58.*cX-.22*hypot(a-x,b-y)
    if Q:v+=.22*hypot(a-Q['x'],b-Q['y'])
    if v>bv:
     bv,Y=(v,(a,b))
  elif ad and Q:
   fx,fy=(float(Q['x']),float(Q['y']))
   bF=[(fx+cos(i*pi/4.)*280.,fy+sin(i*pi/4.)*280.)for i in range(8)]+P['graph'][1]
   bv,Y=(-A,(x,y))
   for a,b in bF:
    if o(a,b,Z,w,h)<P['pad']:continue
    fd=hypot(a-fx,b-fy)
    if fd<210. or fd>410. or(not f(a,b,fx,fy,am)):continue
    db=min((hypot(a-e['x'],b-e['y'])for e in V))
    v=-abs(fd-285.)*.9+min(340.,db)*.75-.28*hypot(a-x,b-y)
    if v>bv:
     bv,Y=(v,(a,b))
  elif au:
   cx,cy=(w*.5,h*.5)
   hx,hy=(tx-cx,ty-cy)
   hd=max(1.,hypot(hx,hy))
   Y=(tx-hx/hd*95.+.35*aM,ty-hy/hd*95.+.35*aN)
   if D(Y[0],Y[1],af,w,h):Y=(tx+.35*aM,ty+.35*aN)
   if D(Y[0],Y[1],af,w,h):
    Y=(tx,ty)
  else:
   Y=(tx+.35*aM,ty+.35*aN)
   if D(Y[0],Y[1],af,w,h):Y=(tx,ty)
  P['way'],P['pfr']=(N(x,y,Y[0],Y[1],P['graph']),ao)
 aG=P . get('way',(tx,ty))
 al=P . setdefault('hist',[])
 al . append((x,y))
 if len(al)>24:al . pop(0)
 if ao>P . get('unstick',-1)and len(al)==24:
  cM=sum((hypot(a[0]-b[0],a[1]-b[1])for a,b in zip(al,al[1:])))
  if cM>60. and hypot(x-al[0][0],y-al[0][1])<25.:
   P['turn']*=-1
   P['unstick']=ao+20
   al . clear()
 if ad and Q:
  fx,fy=(float(Q['x']),float(Q['y']))
  cN=f(x,y,fx,fy,am)
  bA=not cN or hypot(x-fx,y-fy)<215. or hypot(x-fx,y-fy)>390.
 else:
  bA=not cF or not f(x,y,tx,ty,P['graph'][0])
 if ag or bA:
  wx,wy=(aG[0]-x,aG[1]-y)
  aq=max(1.,hypot(wx,wy))
  wx,wy=(wx/aq,wy/aq)
 elif ad and Q:
  fx,fy=(float(Q['x']),float(Q['y']))
  cn,co=(fx-x,fy-y)
  fd=max(1.,hypot(cn,co))
  cp,cq=(cn/fd,co/fd)
  aP=max(-1.2,min(1.2,(fd-285.)/70.))
  aQ=P['turn']
  wx,wy=(cp*aP-cq*aQ*.85,cq*aP+cp*aQ*.85)
  aq=max(.1,hypot(wx,wy))
  wx,wy=(wx/aq,wy/aq)
 else:
  aP=max(-1.5,min(1.8 if au else 1.5,(ba-ab)/(52. if au else 65.)))
  aQ=P['turn']
  cf=(.45 if bQ>.2 else .92)if au else .85
  wx=ux*aP-uy*aQ*cf+aM/max(1.,X)*.35
  wy=uy*aP+ux*aQ*cf+aN/max(1.,X)*.35
  if au:
   cx,cy=(w*.5,h*.5)
   cd=max(1.,hypot(cx-tx,cy-ty))
   wx+=(cx-tx)/cd*.28
   wy+=(cy-ty)/cd*.28
  aq=max(.1,hypot(wx,wy))
  wx,wy=(wx/aq,wy/aq)
 aw=min(15,max(3,ceil((.7 if bq else .62)/U)))
 hz=aw*U
 az=[]
 for b in ar:
  if b . get('owner_id')==R['id']:continue
  bx,by,vx,vy=(float(b . get('x',0.)),float(b . get('y',0.)),float(b . get('vx',0.)),float(b . get('vy',0.)))
  bs=hypot(vx,vy)
  bW=hypot(bx-x,by-y)
  if bs<1. or bW>(bs+X)*hz+42.:continue
  ac=hz
  if vx>0.:
   ac=min(ac,(w-bx)/vx)
  elif vx<0.:
   ac=min(ac,-bx/vx)
  if vy>0.:
   ac=min(ac,(h-by)/vy)
  elif vy<0.:
   ac=min(ac,-by/vy)
  if not b . get('ignore_walls')and b . get('owner_id')!='FORT':
   for cR in am:
    ac=min(ac,G(bx,by,vx,vy,cR,hz))
  if ac>0.:az . append((max(0.,bW-25.)/(bs+X),bx,by,vx,vy,0.,ac,1.,None))
 for e in V:
  if e . get('ammo')==0:continue
  ex,ey=(float(e['x']),float(e['y']))
  bd=hypot(x-ex,y-ey)
  if bd<1. or bd>min(370.,ae*hz+60.):continue
  aC=bool(e . get('cooldown_ready'))
  ri=0. if aC else max(U,P['cd']-P['snc']. get(e['id'],9.))
  if not aC and ri>.12 and(bd>180.):continue
  if not f(ex,ey,x,y,am):continue
  be=atan2(y-ey,x-ex)
  kf=min(aw-1,int(ri/U))if not aC else 0
  az . append((ri+bd/(ae+X),ex+cos(be)*22.,ey+sin(be)*22.,cos(be)*ae,sin(be)*ae,ri,hz,.8 if aC else .3,(e,0.,kf)))
 if Q and bq:
  fx,fy=(float(Q['x']),float(Q['y']))
  bX=hypot(x-fx,y-fy)
  bf=atan2(y-fy,x-fx)
  cO=0. if Q . get('cooldown_ready')else max(U,P['fcd']-P['fel'])
  fa=Q . get('turret_angle',bf)
  cP=0. if Q . get('turret_aligned')else abs((bf-fa+pi)%(2.*pi)-pi)/max(.2,P['fturn'])
  aO=max(cO,cP)
  if aO<hz-U*.5 and bX>1.:
   kf=min(aw-1,max(0,int(aO/U)))
   wf=.85 if aO<=2.*U else .42
   for bG in(-.13,0.,.13):
    ca,sa=(cos(bf+bG),sin(bf+bG))
    az . append((aO+bX/(ae+X),fx+ca*34.,fy+sa*34.,ca*ae,sa*ae,aO,hz,wf,(Q,bG,kf)))
 az . sort(key=lambda dc:dc[0])
 del az[32:]
 bS=[]
 for e in V+([Q]if Q else[]):
  ex,ey=(float(e['x']),float(e['y']))
  if hypot(ex-x,ey-y)>X*hz*2.+120.:continue
  aR,aS=aA . get(e['id'],(0.,0.))
  bY=[]
  for _ in range(aw):
   ex,ey=B(ex,ey,aR*U,aS*U,af,w,h)
   bY . append((ex,ey))
  bS . append((e,bY))
 bZ,cb=({},{})
 if ar:
  for e in V:
   cr,cs=(0,False)
   aR,aS=aA[e['id']]
   for b in ar:
    bJ=b . get('owner_id')
    if bJ==e['id']:continue
    bx,by,ah,ai=(b . get('x',0.),b . get('y',0.),b . get('vx',0.),b . get('vy',0.))
    aJ=ah*ah+ai*ai
    if aJ<=1.:continue
    bj,bk=(e['x']-bx,e['y']-by)
    bK=(bj*ah+bk*ai)/aJ
    if .02<=bK<=.5 and hypot(bj-ah*bK,bk-ai*bK)<56.:
     if bJ=='FORT'or bJ!=R['id']:cs=True
    if len(V)>1:
     bl,bm=(ah-aR,ai-aS)
     ct=bl*bl+bm*bm
     if ct>1.:
      tc=(bj*bl+bk*bm)/ct
      if 0.<tc<.55 and max(abs(bj-bl*tc),abs(bk-bm*tc))<=15.:cr+=1
   bZ[e['id']],cb[e['id']]=(cr,cs)
 bT=bool(R . get('cooldown_ready'))and aE
 cH=P . get('move','STAY')
 bU=[e for e in V if e . get('ammo')!=0]
 an,aL,cc,ce=(None,bn,True,{})
 def bL(m1,bB):
  cS,cg,ch,cT=M(bB,az,bS,Z,af,Q,w,h,U,X,ae,P['pad'],bp,aA,x,y,R)
  S,T=bB[-1]
  bC=((S-x)*wx+(T-y)*wy)*.68
  if ag or bA:
   bC+=.35*(hypot(x-aG[0],y-aG[1])-hypot(S-aG[0],T-aG[1]))
  elif not ad:
   bC+=(.22 if au else .14)*(abs(ba-ab)-abs(hypot(S-tx,T-ty)-ab))
  ak=bC-cS+min(65.,o(S,T,Z,w,h))*.07
  if R . get('wall_touching'):ak+=14.*(min(P['pad']+8.,o(S,T,Z,w,h))-cA)
  if Q:
   ci=240. if ad else 310.
   ak+=(.95 if bq else .8)*(min(ci,hypot(S-Q['x'],T-Q['y']))-min(ci,hypot(x-Q['x'],y-Q['y'])))
  if len(bU)>=2:
   aT=[]
   for e in bU:
    cu,cv=(e['x']-S,e['y']-T)
    ed=hypot(cu,cv)
    if 1.<ed<380.:aT . append((cu/ed,cv/ed))
   if len(aT)>=2:
    md=min((aT[0][0]*dh+aT[0][1]*di for dh,di in aT[1:]))
    if md<-.35:ak-=(-.35-md)*18.
  if m1==cH:ak+=.8
  if m1!='STAY'and hypot(S-x,T-y)<.1:ak-=8.
  aU,aI=(None,0.)
  if bT:
   sx,sy=bB[0]
   for e in V:
    aB=e . get('hp',100)
    aV=aB-bZ . get(e['id'],0)*aa
    if aV<=0 and len(V)>1 and(not aK):continue
    aR,aS=aA[e['id']]
    ap=P['evd']. get(e['id'],.22)
    q,_=K(sx,sy,e,aR,aS,ae,X,am,af,Z,Q,U,W,R,ap,w,h)
    if q<=0.:continue
    bi=cb . get(e['id'],False)
    if bi:q=min(1.,q+.2)
    aD=.18 if aK else .5 if at>16 else .58 if at>7 else .72
    if not aK and ap>.5 and(hypot(e['x']-sx,e['y']-sy)>145.)and(not bi):aD+=.12
    if bt and e . get('ammo')!=0 and(hypot(e['x']-sx,e['y']-sy)>135.)and(W>10.)and(not bi):aD=max(aD,.78)
    if bi:aD-=.15
    if W<12.:aD-=.22
    if 0<aV<=aa or aB<=aa:aD-=.18
    if q<aD:continue
    v=q*(1.+68./max(20.,aV if aV>0 else aB))+(1.7 if 0<aV<=aa else 0.)
    if v>aI:aU,aI=(e['id'],v)
   if Q and(br or(ad and(aU is None or aI<1.85))):
    qf,_=K(sx,sy,Q,0.,0.,ae,X,am,af,Z,Q,U,W,R,0.,w,h)
    if qf>=.8:
     fv=3.2 if br else 1.95
     if fv>aI:aU,aI=(Q['id'],fv)
   ak+=min(9.5,aI*3.)
  return((-cg,-ch,ak),{'move':m1,'fire':bool(bT and aU),'target_id':aU},cg>0. or ch>0. or cT)
 for m1,ax,ay in H:
  S,T,tr=(x,y,[])
  for _ in range(aw):
   S,T=B(S,T,ax*X*U,ay*X*U,af,w,h)
   tr . append((S,T))
  ce[m1]=tr
  sc,bH,cU=bL(m1,tr)
  if not cU:cc=False
  if an is None or sc>an:an,aL=(sc,bH)
 if cc and aw>=5 and az:
  bD=2
  for m1,cj in ce . items():
   cY,cZ=cj[bD-1]
   for m2 in L[m1]:
    dd,de=J[m2]
    S,T,cw=(cY,cZ,cj[:bD])
    for _ in range(aw-bD):
     S,T=B(S,T,dd*X*U,de*X*U,af,w,h)
     cw . append((S,T))
    sc,bH,_=bL(m1,cw)
    if sc>an:an,aL=(sc,bH)
 P . update(prev={t['id']:(t['x'],t['y'],t . get('hp',100),t . get('shots_fired',0),bool(t . get('wall_touching',False)))for t in[R]+V},frame=ao,left=W,move=aL['move'],target=bR,protect=ag,action=dict(aL))
 return aL

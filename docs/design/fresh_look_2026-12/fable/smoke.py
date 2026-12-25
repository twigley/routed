import time, numpy as np
from gridrouter import Grid, pathfinder, total_cost
rng = np.random.default_rng(1)
def make(W,H,L,n,rng):
    g = Grid(W,H,L)
    used=set(); nets=[]
    while len(nets)<n:
        x1,y1=rng.integers(0,W),rng.integers(0,H)
        d = rng.integers(3, max(4,W//2))
        ang = rng.uniform(0,2*np.pi)
        x2=int(round(x1+d*np.cos(ang))); y2=int(round(y1+d*np.sin(ang)))
        if not(0<=x2<W and 0<=y2<H): continue
        if (x1,y1) in used or (x2,y2) in used or (x1,y1)==(x2,y2): continue
        used.add((x1,y1)); used.add((x2,y2))
        i=len(nets); a=g.node(x1,y1,0); b=g.node(x2,y2,0)
        g.owner[a]=i; g.owner[b]=i
        nets.append((a,b))
    return g,nets
for n in (40,80,120,160):
    t=time.time(); ok=0; sw=[]
    for s in range(10):
        g,nets=make(40,40,2,n,np.random.default_rng(s))
        r=pathfinder(g,nets)
        ok+=r['success']; sw.append(r['sweeps'])
    print(n, ok, sw, round(time.time()-t,2))

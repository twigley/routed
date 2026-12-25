"""'One flood, every position': price a part at every board position from the router's own distance fields. 2-layer grid, through-hole pins, 2-pin nets."""
import os
os.environ.setdefault("NUMBA_NUM_THREADS","1")
import numpy as np, math, time, sys
from gridrt import *
from gridrt import field
VIA=3.0; PP=2
class Board:
    def __init__(s,W,parts,nets,pos,seed=0):
        """parts[i]=array of (dy,dx) pins, body=(h,w); nets=((part,pin),(part,pin))"""
        s.W=W; s.L=2; s.HW=W*W; s.N=2*s.HW; s.parts=parts; s.nets=nets; s.pos=[tuple(p) for p in pos]
        s.occ=np.zeros(s.N,np.int32); s.hist=np.zeros(s.N); s.paths=[None]*len(nets); s.pres=0.5
        s.pn=[{} for _ in parts]
        for n,(a,b) in enumerate(nets): s.pn[a[0]][a[1]]=n; s.pn[b[0]][b[1]]=n
        s.b=[np.empty(s.N),np.empty(s.N,np.int64),np.empty(10*s.N),np.empty(10*s.N,np.int64)]; s.setown(); s.rng=np.random.default_rng(seed)
    def cell(s,pt): p=s.pos[pt[0]]; o=s.parts[pt[0]][0][pt[1]]; return int((p[0]+o[0])*s.W+p[1]+o[1])
    def setown(s):
        s.own=np.full(s.HW,-1,np.int64)
        for i,(pins,_) in enumerate(s.parts):
            for k in range(len(pins)): s.own[s.cell((i,k))]=s.pn[i].get(k,-2) if s.pn[i].get(k) is not None else -2
    def cost(s,n,ignore=None):
        o=np.maximum(s.occ+1-1,0); c=(1+s.hist)*(1+s.pres*o)-1.0
        ow=s.own.copy()
        if ignore is not None:
            for k in range(len(s.parts[ignore][0])): ow[s.cell((ignore,k))]=-1
        bl=(ow!=-1)&(ow!=n); c[:s.HW][bl]=np.inf; c[s.HW:][bl]=np.inf; return c
    def flood(s,srccell,c,tgt=-1):
        src=np.array([srccell,srccell+s.HW]); field(2,s.W,s.W,c,src,2,VIA,tgt,*s.b); return s.b[0]
    def rip(s,n):
        if s.paths[n] is not None: s.occ[s.paths[n]]-=1; s.paths[n]=None
    def route(s,n):
        a,b=s.nets[n]; ca,cb=s.cell(a),s.cell(b); D=s.flood(ca,s.cost(n))
        t=cb if D[cb]<=D[cb+s.HW] else cb+s.HW
        if D[t]==np.inf: return np.inf
        p=[];u=t
        while u>=0: p.append(u);u=s.b[1][u]
        s.paths[n]=np.array(p); s.occ[s.paths[n]]+=1; return D[t]
    def bad(s,n): return s.paths[n] is None or (s.occ[s.paths[n]]>1).any()
    def sweep(s):
        o=s.rng.permutation(len(s.nets)); k=0
        for n in o:
            if s.bad(n): s.rip(n); s.route(n); k+=1
        ov=s.occ>1; s.hist[ov]+=0.4*(s.occ[ov]-1); s.pres=min(s.pres*1.4,1e4); return k,int(ov.sum()),sum(s.bad(n) for n in range(len(s.nets)))
    def legalmask(s,i,gap=1):
        h,w=s.parts[i][1]; W=s.W; m=np.zeros((W,W),bool); m[1:W-h,1:W-w]=True
        for j,(p,(hh,ww)) in enumerate(zip(s.pos,[q[1] for q in s.parts])):
            if j==i: continue
            y,x=p; m[max(0,y-h-gap+1):y+hh+gap, max(0,x-w-gap+1):x+ww+gap]=False
        return m
    def costmap(s,i,mode='flood'):
        """price of part i at every position, all at once. The nets of i must be ripped."""
        W=s.W; h,w=s.parts[i][1]; C=np.zeros((W,W)); yy,xx=np.mgrid[0:W,0:W]
        occpr=(s.pres*(s.occ[:s.HW]+s.occ[s.HW:])+0).reshape(W,W)
        for k,o in enumerate(s.parts[i][0]):
            n=s.pn[i].get(k)
            if n is not None:
                a,b=s.nets[n]; other=b if a==(i,k) else a
                if other[0]==i: continue
                if mode=='flood':
                    D=s.flood(s.cell(other),s.cost(n,ignore=i)); F=np.minimum(D[:s.HW],D[s.HW:]).reshape(W,W)
                else:
                    c=s.cell(other); F=(np.abs(yy-c//W)+np.abs(xx-c%W)).astype(float)
            else: F=np.zeros((W,W))
            if mode=='flood': F=F+occpr
            S=np.full((W,W),np.inf); oy,ox=int(o[0]),int(o[1]); S[:W-oy,:W-ox]=F[oy:,ox:]; C+=S
        C[~s.legalmask(i)]=np.inf; return C
    def netsof(s,i): return sorted(set(s.pn[i].values()))
def make(W,np_,M,seed,loc=0.35):
    r=np.random.default_rng(seed); parts=[]
    for _ in range(np_):
        k=int(r.integers(2,6)); 
        if r.random()<.4: pins=[(1,1),(1,4)]; body=(3,6)
        else: k+=2; pins=[(1,1+PP*q) for q in range(k)]+[(6,1+PP*q) for q in range(k)]; body=(8,PP*k+1)
        if r.random()<.5: pins=[(b,a) for a,b in pins]; body=body[::-1]
        parts.append((np.array(pins),body))
    free=[(i,k) for i,p in enumerate(parts) for k in range(len(p[0]))]; z=r.uniform(0,1,(np_,2)); nets=[]
    while len(nets)<M and len(free)>1:
        a=free.pop(int(r.integers(len(free)))); c=[f for f in free if f[0]!=a[0]]
        if not c: break
        w=np.array([math.exp(-math.dist(z[f[0]],z[a[0]])/loc) for f in c]); b=c[int(r.choice(len(c),p=w/w.sum()))]; free.remove(b); nets.append((a,b))
    return parts,nets
def sa(W,parts,nets,seed,steps=60000):
    """wirelength annealing on the grid, no overlaps"""
    r=np.random.default_rng(seed); n=len(parts); pos=None
    for a in range(200):   # random legal start, big parts first
        pos=[None]*n; ok=True
        for i in sorted(range(n),key=lambda i:-parts[i][1][0]*parts[i][1][1]):
            for t in range(500):
                h,w=parts[i][1]; y,x=int(r.integers(1,W-h)),int(r.integers(1,W-w))
                if all(p is None or y+h+1<=p[0] or p[0]+q[1][0]+1<=y or x+w+1<=p[1] or p[1]+q[1][1]+1<=x for p,q in zip(pos,parts)): pos[i]=(y,x);break
            else: ok=False;break
        if ok: break
    assert ok
    nb_=[[] for _ in parts]
    for a,b in nets: nb_[a[0]].append((a[1],b)); nb_[b[0]].append((b[1],a))
    def wl(i,p):
        c=0
        for k,(j,q) in nb_[i]:
            o=parts[i][0][k]; pj=pos[j]; oj=parts[j][0][q]; c+=abs(p[0]+o[0]-pj[0]-oj[0])+abs(p[1]+o[1]-pj[1]-oj[1])
        return c
    for s in range(steps):
        T=W*1.0*(0.1/W)**(s/steps); i=int(r.integers(n)); h,w=parts[i][1]; R=max(1,int(W*(1-s/steps)**2)); y=int(np.clip(pos[i][0]+r.integers(-R,R+1),1,W-h-1)); x=int(np.clip(pos[i][1]+r.integers(-R,R+1),1,W-w-1))
        if not all(j==i or y+h+1<=p[0] or p[0]+q[1][0]+1<=y or x+w+1<=p[1] or p[1]+q[1][1]+1<=x for j,(p,q) in enumerate(zip(pos,parts))): continue
        d=wl(i,(y,x))-wl(i,pos[i])
        if d<=0 or r.random()<math.exp(-d/T): pos[i]=(y,x)
    return pos
if __name__=="__main__":
    from scipy.stats import spearmanr
    # A: does the one-flood price agree with really moving the part and routing again?
    rs=[];rm=[];tf=[];tr=[]
    for seed in range(6):
        W=70; parts,nets=make(W,22,60,seed); pos=sa(W,parts,nets,seed); b=Board(W,parts,nets,pos)
        for _ in range(5): st=b.sweep()
        r=np.random.default_rng(seed)
        for i in r.choice(len(parts),4,replace=False):
            i=int(i); ns=b.netsof(i)
            if len(ns)<2: continue
            keep=b.pos[i]
            for n in ns: b.rip(n)
            t=time.time(); C=b.costmap(i); tf.append(time.time()-t); Cm=b.costmap(i,'manh'); L=np.argwhere(np.isfinite(C)); 
            if len(L)<40: 
                for n in ns:b.route(n)
                continue
            act=[];pr=[];pm=[];t=time.time()
            for y,x in L[r.choice(len(L),40,replace=False)]:
                b.pos[i]=(int(y),int(x)); b.setown(); c=0
                for n in ns: c+=b.route(n)
                # price of the tracks that now lie under the pins
                c+=sum(b.pres*(sum((b.occ[b.cell((i,k))+l*b.HW]-(1 if b.pn[i].get(k) is not None and b.cell((i,k))+l*b.HW in b.paths[b.pn[i][k]] else 0)) for l in(0,1))) for k in range(len(parts[i][0])))
                for n in ns: b.rip(n)
                act.append(c);pr.append(C[y,x]);pm.append(Cm[y,x])
            tr.append((time.time()-t)/40); b.pos[i]=keep; b.setown()
            for n in ns: b.route(n)
            rs.append(spearmanr(pr,act)[0]); rm.append(spearmanr(pm,act)[0])
        print('seed',seed,'state',st,'rank corr flood',np.round(rs[-4:],3),'manhattan',np.round(rm[-4:],3),flush=True)
    print('median rank correlation with real reroute: flood %.3f, manhattan %.3f | time: all positions %.0f ms, one real trial %.0f ms'%(np.median(rs),np.median(rm),1e3*np.mean(tf),1e3*np.mean(tr)))

"""Two layers, through-hole pads, no vias. Two sketches share one set of movable parts. Each net picks its layer."""
import sys
from main1 import *; from realise import *
def negotiate2(S,iters,pres0,mul=1.4,seed=0):
    rng=np.random.default_rng(seed); M=len(S[0].nets); P=S[0].P
    order=sorted(range(M),key=lambda n:math.dist(P[S[0].nets[n][0]],P[S[0].nets[n][1]])); pres=pres0; best=None
    for it in range(iters):
        bad=[{e for v,e,k in s.violations() if k>0} for s in S]
        todo=[n for n in order if all(s.seq[n] is None for s in S) or any(s.seq[n] and any(e in b for e in s.seq[n]) for s,b in zip(S,bad))]
        if not todo: break
        for n in todo:
            for s in S:
                if s.seq[n] is not None: s.rip(n)
            c0=S[0].route(n,pres); 
            if S[0].seq[n] is not None: S[0].rip(n)
            c1=S[1].route(n,pres)
            if c0<=c1 and c0<math.inf:
                if S[1].seq[n] is not None: S[1].rip(n)
                S[0].route(n,pres)
        tot=sum(total(s) for s in S)
        if best is None or tot<best[0]: best=(tot,[[None if q is None else list(q) for q in s.seq] for s in S])
        for s in S:
            for x,e,k in s.violations():
                if k>0: s.hist[e]=s.hist.get(e,0)+x
        if tot<1e-6: break
        pres*=mul; rng.shuffle(order)
    if best and best[0]<sum(total(s) for s in S)-1e-9:
        for s,q in zip(S,best[1]): s.seq=q; s.rebuild()
def gap2(S,L,half,xy,rot,B,steps=150,margin=0.12,maxstep=0.15):
    n=len(L); np_=sum(len(l) for l in L); part=np.repeat(np.arange(n),[len(l) for l in L]); off=pads(L,np.zeros((n,2)),rot)
    H=np.array([h if r%2==0 else h[::-1] for h,r in zip(half,rot)]); xy=xy.copy(); vel=np.zeros_like(xy); C=[None]*len(S)
    for s in S: s.dirtyE=True
    for st in range(steps):
        F=np.zeros((n,2)); score=0.0
        for q,s in enumerate(S):
            if s.dirtyE:
                c=s.counts(); E=np.array([e for e in s.edges() if not(s.isb[e[0]] and s.isb[e[1]])]); cnt=np.array([c.get(tuple(e),0) for e in E]); need=s.R[E].sum(1)+(cnt+1)*C_+cnt*W_+margin
                sw=s.isb[E[:,0]]; E[sw]=E[sw][:,::-1]; isB=s.isb[E[:,1]]; same=(~isB)&(part[np.minimum(E[:,0],np_-1)]==part[np.minimum(E[:,1],np_-1)])
                Bp=s.P[E[:,1]]; onx=isB&((Bp[:,0]<1e-9)|(Bp[:,0]>B-1e-9)); ony=isB&((Bp[:,1]<1e-9)|(Bp[:,1]>B-1e-9)); co=onx&ony; C[q]=(E,need,isB,same,onx&~co,ony&~co); s.dirtyE=False
            E,need,isB,same,onx,ony=C[q]
            d=s.P[E[:,0]]-s.P[E[:,1]]; d[onx,1]=0; d[ony,0]=0; ln=np.hypot(d[:,0],d[:,1])+1e-12; v=np.maximum(0,need-ln); v[same]=0; score+=v.sum(); f=(v/ln)[:,None]*d
            np.add.at(F,part[E[:,0]],f); k=~isB; np.add.at(F,part[E[k,1]],-f[k])
        dx=xy[:,None]-xy[None]; o=H[:,None]+H[None]-np.abs(dx); i,j=np.where((o>0).all(2)&~np.eye(n,dtype=bool)); ov=0.0
        for a,b in zip(i,j):
            ax=int(np.argmin(o[a,b])); F[a,ax]+=o[a,b,ax]*(1 if dx[a,b,ax]>=0 else -1); ov=max(ov,o[a,b,ax])
        eL=np.maximum(0,H-xy); eR=np.maximum(0,xy+H-B); F+=eL-eR; ov=max(ov,eL.max(),eR.max())
        if score+5*ov<1e-3: break
        vel=0.8*vel+0.25*F; m=np.abs(vel).max()
        if m>maxstep: vel*=maxstep/m
        a=1.0
        for _ in range(8):
            nx=xy+a*vel; old=[s.P.copy() for s in S]
            for s in S: s.P[:np_]=off+nx[part]
            if all(s.valid() for s in S):
                xy=nx
                for s in S: s.lawson()
                break
            for s,p in zip(S,old): s.P=p
            a*=.5
        else: vel[:]=0
    return xy,ov
def loop2(L,half,nets,xy,rot,B,rounds=10,move=True,seed=0):
    S=[sketch(L,xy,rot,nets,B) for _ in(0,1)]; best=(1e9,)
    for r in range(rounds):
        for s in S:
            if s.dirty: s.rebuild()
        negotiate2(S,6,1.3**r,seed=seed+r); ov=0
        if move: xy,ov=gap2(S,L,half,xy,rot,B)
        for s in S:
            if s.dirty: s.rebuild()
        t=sum(total(s) for s in S)+5*max(0,ov-.02)
        if t<best[0]-1e-6: best=(t,xy.copy(),copy.deepcopy(S))
        if t<1e-3: break
    return best
def exact2(S,iters=500):
    f=0;w=0
    for s in S:
        idx=[n for n in range(len(s.nets)) if s.seq[n] is not None]
        if not idx: continue
        q=copy.copy(s); q.nets=[s.nets[n] for n in idx]; q.seq=[s.seq[n] for n in idx]; q.lst={}; r=realise(q,iters=iters); f+=r['fail']; w=max(w,r['worst'])
    return f,w
if __name__=="__main__":
    for seed in range(int(sys.argv[1]),int(sys.argv[2])):
        # random nets with a loose locality, no planarity filter
        L,half=make(12,8,seed); r=np.random.default_rng(seed+500); part=np.repeat(np.arange(len(L)),[len(l) for l in L]); z=r.uniform(0,1,(len(L),2)); free=list(range(len(part))); nets=[]
        r.shuffle(free)
        while len(free)>1 and len(nets)<int(sys.argv[3]):
            a=free.pop(); c=[f for f in free if part[f]!=part[a]]
            if not c: break
            w=np.exp(-np.hypot(*(z[part[c]]-z[part[a]]).T)/0.4); b=int(r.choice(c,p=w/w.sum())); free.remove(b); nets.append((int(a),b))
        area=(4*half[:,0]*half[:,1]).sum()
        for u in(.45,.6):
            B=round(math.sqrt(area/u)); xy,rot,c=anneal(L,half,nets,B,mar=.6,wx=2,seed=seed,steps=600000)
            t=time.time(); b0=loop2(L,half,nets,xy,rot,B,move=False); t0=time.time()-t; e0=exact2(b0[2])
            t=time.time(); b1=loop2(L,half,nets,xy,rot,B); t1=time.time()-t; e1=exact2(b1[2]); mv=np.hypot(*(b1[1]-xy).T)
            print(f"T seed {seed} nets {len(nets)} util {u} B {B} | fixed parts: gap score {b0[0]:.2f} exactfail {e0[0]} ({t0:.1f}s) | moved: gap score {b1[0]:.2f} exactfail {e1[0]} worst {e1[1]:.2f} ({t1:.1f}s) move mean {mv.mean():.2f} max {mv.max():.2f}",flush=True)

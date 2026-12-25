import time,numpy as np,sys
from gridrt import *
from gridrt import field
from xray import layers_exact
@nb.njit(cache=True)
def route_x(H,W,pins,xprice,iters,pres0,presmul,histinc,seed,paths,plen,hist,force):
    """2D, capacity 2, each shared cell costs xprice. Keeps the given paths; nets with force=1 are routed again."""
    N=H*W; M=len(pins); np.random.seed(seed)
    occ=np.zeros(N,np.int32); own=np.full(N,-1,np.int32)
    for n in range(M):
        own[pins[n,0]*W+pins[n,1]]=n; own[pins[n,2]*W+pins[n,3]]=n
        for k in range(plen[n]): occ[paths[n,k]]+=1
    dist=np.empty(N); prev=np.empty(N,np.int64); hk=np.empty(8*N); hv=np.empty(8*N,np.int64); cost=np.empty(N); src=np.empty(1,np.int64)
    order=np.arange(M); pres=pres0; over=0
    for it in range(iters):
        for i in range(M-1,0,-1):
            j=np.random.randint(0,i+1); order[i],order[j]=order[j],order[i]
        for oi in range(M):
            n=order[oi]; bad=force[n]==1 and it==0
            for k in range(plen[n]):
                if occ[paths[n,k]]>2: bad=True; break
            if not bad: continue
            for k in range(plen[n]): occ[paths[n,k]]-=1
            for c in range(N):
                o=own[c]
                if o>=0 and o!=n: cost[c]=np.inf
                elif occ[c]==0: cost[c]=0.0
                elif occ[c]==1: cost[c]=xprice+hist[c]
                else: cost[c]=xprice+hist[c]+pres*(occ[c]-1)
            src[0]=pins[n,0]*W+pins[n,1]; t=pins[n,2]*W+pins[n,3]
            field(1,H,W,cost,src,1,0.0,t,dist,prev,hk,hv)
            u=t;k=0
            while u>=0: paths[n,k]=u;k+=1;u=prev[u]
            plen[n]=k
            for q in range(k): occ[paths[n,q]]+=1
        over=0
        for c in range(N):
            if occ[c]>2: over+=1; hist[c]+=histinc*(occ[c]-2)
        if over==0: return 0
        pres=min(pres*presmul,1e4)
    return over
def xray_loop(H,W,pins,xprice=1.0,rounds=60,seed=0,badinc=1.0):
    N=H*W; M=len(pins); paths=np.zeros((M,N),np.int64); plen=np.zeros(M,np.int64); hist=np.zeros(N); force=np.ones(M,np.int64)
    t=time.time(); rng=np.random.default_rng(seed); log=[]
    for r in range(rounds):
        over=route_x(H,W,pins,xprice,60,0.5,1.4,0.4,seed+r,paths,plen,hist,force)
        P=[paths[n,:plen[n]].copy() for n in range(M)]
        if over: hist+=0; force[:]=1; log.append(('over',over)); continue
        v,_,bad=layers_exact(P,N)
        log.append((len(bad),v))
        if not bad: return dict(ok=True,rounds=r+1,vias=v,wl=sum(len(p)-1 for p in P),t=time.time()-t)
        bs=set(bad); hist[list(bs)]+=badinc
        force[:]=0
        for n,p in enumerate(P):
            if bs.intersection(p.tolist()): force[n]=1
    return dict(ok=False,rounds=rounds,log=log[-3:],t=time.time()-t)
if __name__=="__main__":
    H=W=60
    for M in (40,60,80,90,100):
        A=[];B={};C=[]
        for seed in range(5):
            pins=random_pins(H,W,M,seed)
            t=time.time(); it,over,p,h=run(2,H,W,pins,cap=1,viac=3.0,iters=100,seed=seed); t3=time.time()-t
            wl,v=stats(p,H,W); 
            proj=[np.array([c%(H*W) for i,c in enumerate(q) if i==0 or c%(H*W)!=q[i-1]%(H*W)]) for q in p]
            if over==0:
                v2,_,bad=layers_exact(proj,H*W); C.append((v,v2,len(bad)))
            A.append((over==0,wl,v,t3))
            for xp in (0.5,2.0):
                B.setdefault(xp,[]).append(xray_loop(H,W,pins,xp,seed=seed))
        print(f"M={M} 3D ok {sum(a[0] for a in A)}/5 wl {np.mean([a[1] for a in A]):.0f} vias {np.mean([a[2] for a in A]):.0f} t {np.mean([a[3] for a in A]):.1f}s; exact re-layer of 3D result (before,after,bad): {C}")
        for xp,b in B.items():
            g=[x for x in b if x['ok']]
            print(f"   xray xprice={xp}: ok {len(g)}/5",(f"wl {np.mean([x['wl'] for x in g]):.0f} vias {np.mean([x['vias'] for x in g]):.0f} t {np.mean([x['t'] for x in g]):.1f}s rounds {[x['rounds'] for x in g]}" if g else ""),[x.get('log') for x in b if not x['ok']],flush=True)

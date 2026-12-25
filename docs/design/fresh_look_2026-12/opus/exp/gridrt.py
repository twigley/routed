"""Small negotiated-congestion grid router (PathFinder style), numba, CPU.
Grid pitch = track pitch, so one track takes one cell. Written from scratch for these tests."""
import os
os.environ.setdefault("NUMBA_NUM_THREADS","4"); os.environ.setdefault("OMP_NUM_THREADS","4")
import numpy as np, numba as nb

@nb.njit(cache=True)
def _push(hk,hv,n,k,v):
    i=n
    while i>0:
        p=(i-1)>>1
        if hk[p]<=k: break
        hk[i]=hk[p]; hv[i]=hv[p]; i=p
    hk[i]=k; hv[i]=v
    return n+1
@nb.njit(cache=True)
def _pop(hk,hv,n):
    k0=hk[0]; v0=hv[0]; n-=1
    k=hk[n]; v=hv[n]; i=0
    while True:
        c=2*i+1
        if c>=n: break
        if c+1<n and hk[c+1]<hk[c]: c+=1
        if hk[c]>=k: break
        hk[i]=hk[c]; hv[i]=hv[c]; i=c
    hk[i]=k; hv[i]=v
    return k0,v0,n

@nb.njit(cache=True)
def field(L,H,W,cost,src,nsrc,viac,tgt,dist,prev,hk,hv):
    """Dijkstra from src cells. cost[cell]=price of entering. tgt<0: flood all. Returns nothing, fills dist/prev."""
    N=L*H*W; HW=H*W
    for i in range(N): dist[i]=np.inf; prev[i]=-1
    n=0
    for i in range(nsrc):
        dist[src[i]]=0.0; n=_push(hk,hv,n,0.0,src[i])
    while n>0:
        d,u,n=_pop(hk,hv,n)
        if d>dist[u]: continue
        if u==tgt: return d
        l=u//HW; r=u-l*HW; y=r//W; x=r-y*W
        for m in range(6):
            if m==0:
                if x==0: continue
                v=u-1; c=1.0
            elif m==1:
                if x==W-1: continue
                v=u+1; c=1.0
            elif m==2:
                if y==0: continue
                v=u-W; c=1.0
            elif m==3:
                if y==H-1: continue
                v=u+W; c=1.0
            elif m==4:
                if l==0: continue
                v=u-HW; c=viac
            else:
                if l==L-1: continue
                v=u+HW; c=viac
            if cost[v]==np.inf: continue
            nd=d+c*1.0+cost[v]
            if nd<dist[v]-1e-12:
                dist[v]=nd; prev[v]=u; n=_push(hk,hv,n,nd,v)
    return np.inf

@nb.njit(cache=True)
def route_all(L,H,W,blk,pins,cap,viac,iters,pres0,presmul,histinc,seed,order,paths,plen,hist):
    """pins[n]=(sy,sx,ty,tx) through-hole pins (all layers). blk[cell]=1 blocked. Pin cells blocked for other nets.
    paths[n,:] cells. Returns (iterations used, overused cells)."""
    N=L*H*W; HW=H*W; M=len(pins)
    np.random.seed(seed)
    occ=np.zeros(N,np.int32); own=np.full(HW,-1,np.int32)
    for n in range(M):
        own[pins[n,0]*W+pins[n,1]]=n; own[pins[n,2]*W+pins[n,3]]=n
    dist=np.empty(N); prev=np.empty(N,np.int64); hk=np.empty(8*N); hv=np.empty(8*N,np.int64)
    cost=np.empty(N); src=np.empty(L,np.int64)
    pres=pres0; best=1<<30
    over=0
    for it in range(iters):
        for oi in range(M):
            n=order[oi]
            # rip only if illegal (after first iteration)
            if it>0:
                bad=False
                for k in range(plen[n]):
                    if occ[paths[n,k]]>cap: bad=True; break
                if not bad: continue
            for k in range(plen[n]): occ[paths[n,k]]-=1
            for c in range(N):
                o=own[c%HW]
                if blk[c]==1 or (o>=0 and o!=n): cost[c]=np.inf
                else:
                    ov=occ[c]+1-cap
                    p=hist[c]
                    if ov>0: cost[c]=(1.0+p)*(1.0+pres*ov)-1.0
                    else: cost[c]=p
            s=pins[n,0]*W+pins[n,1]; t=pins[n,2]*W+pins[n,3]
            for l in range(L): src[l]=s+l*HW
            # any-layer target: use layer 0 pin cell, pin via is free (through-hole)
            field(L,H,W,cost,src,L,viac,-1,dist,prev,hk,hv)
            bt=t; 
            for l in range(L):
                if dist[t+l*HW]<dist[bt]: bt=t+l*HW
            plen[n]=0
            if dist[bt]==np.inf: continue
            u=bt; k=0
            while u>=0 and k<paths.shape[1]:
                paths[n,k]=u; k+=1; u=prev[u]
            plen[n]=k
            for q in range(k): occ[paths[n,q]]+=1
        over=0
        for c in range(N):
            if occ[c]>cap:
                over+=1; hist[c]+=histinc*(occ[c]-cap)
        if over==0: return it+1,0
        pres=min(pres*presmul,1e4)
        # shuffle order
        for i in range(M-1,0,-1):
            j=np.random.randint(0,i+1); order[i],order[j]=order[j],order[i]
    return iters,over

def run(L,H,W,pins,cap=1,viac=3.0,iters=60,pres0=0.5,presmul=1.4,histinc=0.4,seed=0,blk=None):
    M=len(pins); N=L*H*W
    if blk is None: blk=np.zeros(N,np.uint8)
    paths=np.zeros((M,min(N,4*(H+W)*L+N//4)),np.int64); plen=np.zeros(M,np.int64); hist=np.zeros(N)
    d=np.abs(pins[:,0]-pins[:,2])+np.abs(pins[:,1]-pins[:,3]); order=np.argsort(d).astype(np.int64)
    it,over=route_all(L,H,W,blk,pins,cap,viac,iters,pres0,presmul,histinc,seed,order,paths,plen,hist)
    return it,over,[paths[n,:plen[n]].copy() for n in range(M)],hist

def stats(paths,H,W):
    HW=H*W; wl=v=0
    for p in paths:
        for a,b in zip(p[:-1],p[1:]):
            if abs(a-b)==HW: v+=1
            else: wl+=1
    return wl,v

def illegal_nets(paths,cap,N):
    occ=np.zeros(N,int)
    for p in paths: occ[p]+=1
    return sum(1 for p in paths if len(p)==0 or (occ[p]>cap).any())

def random_pins(H,W,M,seed,maxd=None,mind=4):
    r=np.random.default_rng(seed); used=set(); out=[]
    def ok(y,x): return all((y+a,x+b) not in used for a in(-1,0,1) for b in(-1,0,1))
    while len(out)<M:
        y,x=int(r.integers(1,H-1)),int(r.integers(1,W-1))
        if maxd: y2=int(np.clip(y+r.integers(-maxd,maxd+1),1,H-2)); x2=int(np.clip(x+r.integers(-maxd,maxd+1),1,W-2))
        else: y2,x2=int(r.integers(1,H-1)),int(r.integers(1,W-1))
        if abs(y-y2)+abs(x-x2)<mind or not ok(y,x) or not ok(y2,x2): continue
        used.add((y,x)); used.add((y2,x2)); out.append((y,x,y2,x2))
    return np.array(out,np.int64)

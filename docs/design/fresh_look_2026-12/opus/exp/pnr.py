import os
os.environ.setdefault("NUMBA_NUM_THREADS","4"); os.environ.setdefault("OMP_NUM_THREADS","4")
import numpy as np, numba as nb, math, time
from topo import Sketch, ek, W_, C_
from gridrt import _push,_pop
CUT2=True; RP=0.75; G=4   # pad radius, judge grid cells per pitch
# ---------------- parts ----------------
def ic(k,row=8.0,sp=3.4):
    x=(np.arange(k)-(k-1)/2)*sp
    return np.r_[np.c_[x,np.full(k,-row/2)],np.c_[x[::-1],np.full(k,row/2)]]
def chip(sp=3.6): return np.array([[-sp/2,0],[sp/2,0]])
def make(nic,nchip,seed):
    r=np.random.default_rng(seed); L=[ic(int(r.integers(2,5))) for _ in range(nic)]+[chip() for _ in range(nchip)]
    half=np.array([np.abs(l).max(0)+RP+0.25 for l in L])
    return L,half
ROT=[np.array(m,float) for m in([[1,0],[0,1]],[[0,-1],[1,0]],[[-1,0],[0,-1]],[[0,1],[-1,0]])]
def pads(L,xy,rot):
    return np.vstack([l@ROT[r].T+p for l,p,r in zip(L,xy,rot)])
def bpts(B,step=4.0):
    k=max(2,int(round(B/step))); g=np.linspace(0,B,k+1)
    return np.array([(x,y) for x in g for y in(0,B)]+[(x,y) for y in g[1:-1] for x in(0,B)])
def sketch(L,xy,rot,nets,B):
    p=pads(L,xy,rot); b=bpts(B); P=np.r_[p,b]
    s=Sketch(P,np.r_[np.full(len(p),RP),np.zeros(len(b))],np.r_[np.zeros(len(p)),np.ones(len(b))],nets); s.box=(0,0,B,B); s.lst={}; s.part=np.r_[np.repeat(np.arange(len(L)),[len(l) for l in L]),np.full(len(b),-1)]; return s
# ---------------- baseline placer: annealing on length + crossings + overlap ----------------
@nb.njit(cache=True)
def _cost(PX,PY,x,y,r,ofs,LX,LY,HX,HY,net,B,mar,wx,part):
    n=len(x)
    for i in range(n):
        for k in range(ofs[i],ofs[i+1]):
            a,b=LX[k],LY[k]
            if r[i]==1: a,b=-b,a
            elif r[i]==2: a,b=-a,-b
            elif r[i]==3: a,b=b,-a
            PX[k]=x[i]+a; PY[k]=y[i]+b
    c=0.0
    for e in range(len(net)): c+=math.hypot(PX[net[e,0]]-PX[net[e,1]],PY[net[e,0]]-PY[net[e,1]])
    for i in range(n):
        hx,hy=(HX[i],HY[i]) if r[i]%2==0 else (HY[i],HX[i])
        c+=50*(max(0,hx+mar/2-x[i])+max(0,x[i]+hx+mar/2-B)+max(0,hy+mar/2-y[i])+max(0,y[i]+hy+mar/2-B))
        for j in range(i):
            gx,gy=(HX[j],HY[j]) if r[j]%2==0 else (HY[j],HX[j])
            ox=hx+gx+mar-abs(x[i]-x[j]); oy=hy+gy+mar-abs(y[i]-y[j])
            if ox>0 and oy>0: c+=50*min(ox,oy)
    if wx>0:
        for e in range(len(net)):
            a,b=net[e]; ax,ay,bx,by=PX[a],PY[a],PX[b],PY[b]
            for f in range(e):
                q,d=net[f]; cx,cy,dx,dy=PX[q],PY[q],PX[d],PY[d]
                d1=(bx-ax)*(cy-ay)-(by-ay)*(cx-ax); d2=(bx-ax)*(dy-ay)-(by-ay)*(dx-ax)
                d3=(dx-cx)*(ay-cy)-(dy-cy)*(ax-cx); d4=(dx-cx)*(by-cy)-(dy-cy)*(bx-cx)
                if d1*d2<0 and d3*d4<0: c+=wx
    return c
@nb.njit(cache=True)
def _sa(x,y,r,ofs,LX,LY,HX,HY,net,B,mar,wx,steps,seed,T0,T1):
    np.random.seed(seed); n=len(x); PX=np.empty(ofs[-1]);PY=np.empty(ofs[-1]); part=ofs
    c=_cost(PX,PY,x,y,r,ofs,LX,LY,HX,HY,net,B,mar,wx,part); bc=c; bx,by,br=x.copy(),y.copy(),r.copy()
    for s in range(steps):
        T=T0*(T1/T0)**(s/steps); f=1-s/steps
        i=np.random.randint(n); ox,oy,oR=x[i],y[i],r[i]; j=-1; u=np.random.random()
        if u<0.6:
            sc=0.3+B*0.4*f*f; x[i]=min(B,max(0,x[i]+np.random.normal()*sc)); y[i]=min(B,max(0,y[i]+np.random.normal()*sc))
        elif u<0.8: r[i]=np.random.randint(4)
        else:
            j=np.random.randint(n); x[i],x[j]=x[j],x[i]; y[i],y[j]=y[j],y[i]
        c2=_cost(PX,PY,x,y,r,ofs,LX,LY,HX,HY,net,B,mar,wx,part)
        if c2<=c or np.random.random()<math.exp((c-c2)/T):
            c=c2
            if c<bc: bc=c; bx[:]=x;by[:]=y;br[:]=r
        else:
            if j>=0: x[i],x[j]=x[j],x[i]; y[i],y[j]=y[j],y[i]
            x[i],y[i],r[i]=ox,oy,oR
    return bx,by,br,bc
def anneal(L,half,nets,B,mar=1.0,wx=0.0,steps=400000,seed=0):
    r=np.random.default_rng(seed); n=len(L); ofs=np.r_[0,np.cumsum([len(l) for l in L])]; A=np.vstack(L)
    x,y,ro,c=_sa(r.uniform(5,B-5,n),r.uniform(5,B-5,n),r.integers(0,4,n),ofs,A[:,0].copy(),A[:,1].copy(),half[:,0].copy(),half[:,1].copy(),np.array(nets),float(B),mar,wx,steps,seed,B*1.0,0.05)
    return np.c_[x,y],ro,c
def overlap(half,xy,rot,B,mar=0.0):
    H=np.array([h if r%2==0 else h[::-1] for h,r in zip(half,rot)]); w=0
    w=max(w,(H-xy).max(),(xy+H-B).max())
    for i in range(len(xy)):
        for j in range(i): w=max(w,(H[i]+H[j]+mar-np.abs(xy[i]-xy[j])).min())
    return w
# ---------------- independent judge: fine-grid negotiated router with true clearances ----------------
@nb.njit(cache=True)
def _judge(P,net,N,g,rb,rp,edge,rad,iters,seed,pres0,mul,hinc,out,plen,nopen):
    M=len(net); NN=N*N; np.random.seed(seed)
    padblk=np.full(NN,-1,np.int32) # -1 free, -2 many pads, k = near pad k
    for k in range(len(P)):
        cx,cy=P[k,0]/g,P[k,1]/g; R=int(rb/g)+2
        for i in range(max(0,int(cy)-R),min(N,int(cy)+R+1)):
            for j in range(max(0,int(cx)-R),min(N,int(cx)+R+1)):
                if math.hypot((i*g)-P[k,1],(j*g)-P[k,0])<rb-1e-9: padblk[i*N+j]=k if padblk[i*N+j]==-1 else -2
    owner=np.full(len(P),-1,np.int32)
    for n in range(M): owner[net[n,0]]=n; owner[net[n,1]]=n
    K=np.zeros(NN,np.int32); mark=np.full(NN,-1,np.int64); stamp=0
    cost=np.empty(NN); hist=np.zeros(NN); dist=np.empty(NN); prev=np.empty(NN,np.int64); hk=np.empty(10*NN); hv=np.empty(10*NN,np.int64)
    disc=[(a,b) for a in range(-rad,rad+1) for b in range(-rad,rad+1) if a*a+b*b<rad*rad]
    order=np.argsort(np.array([math.hypot(P[net[n,0],0]-P[net[n,1],0],P[net[n,0],1]-P[net[n,1],1]) for n in range(M)]))
    pres=pres0; e0=edge
    for it in range(iters):
        for oi in range(M):
            n=order[oi]
            if it>0 and plen[n]>0:
                bad=False
                for k in range(plen[n]):
                    if K[out[n,k]]>1: bad=True;break   # own stamp counts 1
                if not bad: continue
            for sgn in(-1,1):
                if sgn==1:
                    for c in range(NN):
                        i=c//N; j=c-i*N; b=padblk[c]
                        if i*g<e0-1e-9 or j*g<e0-1e-9 or (N-1-i)*g<e0-1e-9 or (N-1-j)*g<e0-1e-9: cost[c]=np.inf
                        elif b==-2 or (b>=0 and owner[b]!=n): 
                            cost[c]=np.inf
                        else: cost[c]=(1+hist[c])*(1+pres*K[c])
                        dist[c]=np.inf; prev[c]=-1
                    h=0; a,b=net[n]
                    R=int(rp/g)+1
                    ci,cj=int(P[a,1]/g),int(P[a,0]/g)
                    for i in range(max(0,ci-R),min(N,ci+R+2)):
                        for j in range(max(0,cj-R),min(N,cj+R+2)):
                            if math.hypot(i*g-P[a,1],j*g-P[a,0])<=rp and cost[i*N+j]<np.inf: dist[i*N+j]=0; h=_push(hk,hv,h,0.0,i*N+j)
                    t=-1
                    while h>0:
                        d,u,h=_pop(hk,hv,h)
                        if d>dist[u]: continue
                        i=u//N;j=u-i*N
                        if math.hypot(i*g-P[b,1],j*g-P[b,0])<=rp: t=u;break
                        for di in(-1,0,1):
                            for dj in(-1,0,1):
                                if di==0 and dj==0: continue
                                ii=i+di;jj=j+dj
                                if ii<0 or jj<0 or ii>=N or jj>=N: continue
                                v=ii*N+jj
                                if cost[v]==np.inf: continue
                                nd=d+cost[v]*(1.0 if di==0 or dj==0 else 1.41421356)
                                if nd<dist[v]-1e-12: dist[v]=nd;prev[v]=u;h=_push(hk,hv,h,nd,v)
                    plen[n]=0
                    if t<0: continue
                    k=0;u=t
                    while u>=0: out[n,k]=u;k+=1;u=prev[u]
                    plen[n]=k
                stamp+=1
                for k in range(plen[n]):
                    u=out[n,k]; i=u//N;j=u-i*N
                    for (a1,b1) in disc:
                        ii=i+a1;jj=j+b1
                        if 0<=ii<N and 0<=jj<N:
                            v=ii*N+jj
                            if mark[v]!=stamp: mark[v]=stamp; K[v]+=sgn
        nb_=0;un=0
        for n in range(M):
            if plen[n]==0: un+=1; continue
            b=False
            for k in range(plen[n]):
                if K[out[n,k]]>1: b=True; hist[out[n,k]]+=hinc
            nb_+=b
        nopen[0]=un; nopen[1]=nb_
        if nb_==0 : return it+1   # legal (some nets may have no path at all)
        pres=min(pres*mul,1e5)
        for i in range(M-1,0,-1):
            j=np.random.randint(0,i+1); order[i],order[j]=order[j],order[i]
    return iters
def judge(P,nets,B,iters=60,seed=0,tol=0.0):
    N=int(round(B*G))+1; g=B/(N-1); M=len(nets); out=np.zeros((M,N*N//2),np.int64); pl=np.zeros(M,np.int64); no=np.zeros(2,np.int64)
    rb=RP+C_+W_/2-tol; rad=int(math.ceil(1.0/g-1e-6))
    it=_judge(np.asarray(P,float),np.array(nets,np.int64),N,g,rb,RP,C_+W_/2-tol,rad,iters,seed,0.5,1.3,0.3,out,pl,no)
    # count the fewest nets that must go so that the rest is legal (greedy)
    paths=[out[n,:pl[n]].copy() for n in range(M)]
    un=int(no[0]); fail=un
    if no[1]>0:
        pts=[np.c_[p//N,p%N] for p in paths]; con={n:set() for n in range(M)}
        from scipy.spatial import cKDTree
        tr=[cKDTree(q) if len(q) else None for q in pts]
        for a in range(M):
            for b in range(a):
                if tr[a] is None or tr[b] is None: continue
                if tr[a].query(pts[b])[0].min()<rad-1e-9: con[a].add(b);con[b].add(a)
        while True:
            w=max(con,key=lambda n:len(con[n]))
            if not con[w]: break
            for q in con[w]: con[q].discard(w)
            con[w]=set(); fail+=1
    return fail,it,paths,N
# ---------------- gap program: move the parts so that every gap has room for its strands ----------------
def gap_program(s,L,half,xy,rot,B,steps=300,margin=0.15,cy=0.0,wl=0.0,verbose=False,maxstep=0.15,anchor=None):
    n=len(L); np_=sum(len(l) for l in L); part=np.repeat(np.arange(n),[len(l) for l in L]); off=pads(L,np.zeros((n,2)),rot)
    H=np.array([h if r%2==0 else h[::-1] for h,r in zip(half,rot)]); xy=xy.copy(); vel=np.zeros_like(xy)
    net=np.array(s.nets); s.dirtyE=True; best=(1e9,None); E=None
    for st in range(steps):
        if s.dirtyE or E is None or (CUT2 and st%10==0):
            c=s.counts(); E=np.array([e for e in s.edges() if not(s.isb[e[0]] and s.isb[e[1]])]); cnt=np.array([c.get(tuple(e),0) for e in E]); 
            need=s.R[E].sum(1)+(cnt+1)*C_+cnt*W_+margin; swap=s.isb[E[:,0]]; E[swap]=E[swap][:,::-1]
            c2=s.cuts2() if CUT2 else []
            if c2:
                E2=np.array([x[0] for x in c2]); k2=np.array([x[1] for x in c2]); E=np.r_[E,E2]; need=np.r_[need,s.R[E2].sum(1)+(k2+1)*C_+k2*W_+margin]
            isB=s.isb[E[:,1]]; same=(~isB)&(part[np.minimum(E[:,0],np_-1)]==part[np.minimum(E[:,1],np_-1)]); s.dirtyE=False
            Bp=s.P[E[:,1]]; onx=isB&((Bp[:,0]<1e-9)|(Bp[:,0]>B-1e-9)); ony=isB&((Bp[:,1]<1e-9)|(Bp[:,1]>B-1e-9)); corner=onx&ony; onx&=~corner; ony&=~corner
        d=s.P[E[:,0]]-s.P[E[:,1]]; d[onx,1]=0; d[ony,0]=0; ln=np.hypot(d[:,0],d[:,1])+1e-12
        v=np.maximum(0,need-ln); vv=v.copy(); vv[same]=0
        F=np.zeros((n,2)); f=(vv/ln)[:,None]*d
        np.add.at(F,part[E[:,0]],f); q=~isB; np.add.at(F,part[E[q,1]],-f[q])
        # courtyards and board edge
        ov=0.0
        dx=xy[:,None]-xy[None]; o=H[:,None]+H[None]+cy-np.abs(dx); i,j=np.where((o>0).all(2)&~np.eye(n,dtype=bool))
        for a,b in zip(i,j):
            ax=int(np.argmin(o[a,b])); F[a,ax]+=o[a,b,ax]*(1 if dx[a,b,ax]>=0 else -1); ov=max(ov,o[a,b,ax])
        eL=np.maximum(0,H-xy); eR=np.maximum(0,xy+H-B); F+=eL-eR; ov=max(ov,eL.max(),eR.max())
        tot=max(0,(v[~same]-margin).max()) if (~same).any() else 0; score=v[~same].sum()+5*ov
        if score<best[0]-1e-9: best=(score,xy.copy(),tot,ov)
        if score<1e-3: break
        if wl>0:
            w=s.P[net[:,0]]-s.P[net[:,1]]; w/=np.hypot(w[:,0],w[:,1])[:,None]+1e-9; np.add.at(F,part[net[:,0]],-wl*w); np.add.at(F,part[net[:,1]],wl*w)
        vel=0.8*vel+0.25*F; m=np.abs(vel).max()
        if m>maxstep: vel*=maxstep/m
        a=1.0
        for _ in range(8):
            nx=xy+a*vel; old=s.P.copy(); s.P[:np_]=off+nx[part]
            if s.valid(): xy=nx; s.lawson(); break
            s.P=old; a*=.5
        else: vel[:]=0
    if verbose: print('   gap program steps',st+1,'best score',round(best[0],3),'worst gap',round(best[2],3),'overlap',round(best[3],3))
    # move back to best state continuously is not needed: return best placement
    return xy,score,ov

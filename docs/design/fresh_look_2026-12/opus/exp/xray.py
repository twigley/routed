"""Test 'x-ray' routing: route in 2D with capacity 2, then find the layers exactly (min vias). Compare with 3D negotiated routing."""
import time,sys,numpy as np
from gridrt import *
from scipy.optimize import milp,LinearConstraint,Bounds
from scipy.sparse import coo_matrix

def layers_exact(paths,N,tlimit=20):
    """paths in 2D with at most 2 nets a cell. Returns (vias, layer list per net cell, bad cells)"""
    users={}
    for n,p in enumerate(paths):
        for k,c in enumerate(p): users.setdefault(int(c),[]).append((n,k))
    node={}; nn=0; soft=[]
    for n,p in enumerate(paths):
        prevnode=None; last=False
        for k,c in enumerate(p):
            sh=len(users[int(c)])>1
            if sh:
                if not last:
                    if prevnode is not None: soft.append((prevnode,nn))
                    prevnode=nn; nn+=1
                node[(n,k)]=prevnode
            last=sh
    # parity union-find for hard 'must differ'
    par=list(range(nn)); sg=[0]*nn
    def find(a):
        s=0; r=a
        while par[r]!=r: s^=sg[r]; r=par[r]
        # compress
        while par[a]!=r and a!=r:
            na=par[a]; ns=s^sg[a]; par[a]=r; sg[a]=s; s=ns; a=na
        return r
    def fp(a):
        r=find(a); return r,(sg[a] if a!=r else 0)
    bad=[]
    for c,u in users.items():
        if len(u)==2:
            a,b=node[u[0]],node[u[1]]
            ra,sa=fp(a); rb,sb=fp(b)
            if ra==rb:
                if sa==sb: bad.append(c)
            else: par[ra]=rb; sg[ra]=sa^sb^1
        elif len(u)>2: bad.append(c)
    if nn==0: return 0,[np.zeros(len(p),int) for p in paths],bad
    E=[]; const=0
    for a,b in soft:
        ra,sa=fp(a); rb,sb=fp(b)
        if ra==rb: const+=sa^sb
        else: E.append((ra,rb,sa^sb))
    roots=sorted({r for e in E for r in e[:2]}); ix={r:i for i,r in enumerate(roots)}
    val={}
    vias=const
    if E:
        nr=len(roots); ne=len(E); R=[];C=[];V=[];lo=[];row=0
        for i,(a,b,s) in enumerate(E):
            a,b=ix[a],ix[b]; d=nr+i
            if s==0: # cost if x_a!=x_b : d>=a-b, d>=b-a
                R+=[row]*3;C+=[d,a,b];V+=[1,-1,1];lo.append(0);row+=1
                R+=[row]*3;C+=[d,a,b];V+=[1,1,-1];lo.append(0);row+=1
            else: # cost if x_a==x_b : d>=1-a-b, d>=a+b-1
                R+=[row]*3;C+=[d,a,b];V+=[1,1,1];lo.append(1);row+=1
                R+=[row]*3;C+=[d,a,b];V+=[1,-1,-1];lo.append(-1);row+=1
        A=coo_matrix((V,(R,C)),shape=(row,nr+ne)).tocsr()
        c=np.r_[np.zeros(nr),np.ones(ne)]
        integ=np.r_[np.ones(nr),np.zeros(ne)]
        res=milp(c,constraints=LinearConstraint(A,lo,np.inf),integrality=integ,bounds=Bounds(0,1),options=dict(time_limit=tlimit))
        x=np.round(res.x[:nr]).astype(int); vias+=int(round(res.fun)); val={r:int(x[ix[r]]) for r in roots}
    return vias,None,bad

def xray(H,W,pins,xprice=0.0,rounds=6,seed=0,**kw):
    """2D route at capacity 2; then exact layers; cells with impossible layers become dearer and the cycle repeats."""
    N=H*W; best=None; t=time.time()
    blk=np.zeros(N,np.uint8)
    it,over,paths,hist=run(1,H,W,pins,cap=2,seed=seed,**kw)
    if over: return dict(ok=False,over=over,t=time.time()-t,it=it)
    v,_,bad=layers_exact(paths,N)
    return dict(ok=not bad,bad=len(bad),vias=v,wl=sum(len(p)-1 for p in paths),t=time.time()-t,it=it)

if __name__=="__main__":
    H=W=60
    for M in (40,60,80,100,120):
        rows=[]
        for seed in range(5):
            pins=random_pins(H,W,M,seed)
            t=time.time(); it,over,p,h=run(2,H,W,pins,cap=1,viac=3.0,iters=60,seed=seed); t3=time.time()-t
            wl,v=stats(p,H,W)
            r=xray(H,W,pins,seed=seed,iters=60)
            rows.append((over==0,wl,v,t3,r))
        ok3=sum(r[0] for r in rows); okx=sum(r[4]['ok'] for r in rows)
        print(f"M={M} 3D ok {ok3}/5 wl {np.mean([r[1] for r in rows]):.0f} vias {np.mean([r[2] for r in rows]):.0f} t {np.mean([r[3] for r in rows]):.1f}s | xray ok {okx}/5 ",[ (r[4].get('bad'),r[4].get('over'),r[4].get('wl'),r[4].get('vias'),round(r[4]['t'],1)) for r in rows],flush=True)

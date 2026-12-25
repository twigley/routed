"""Turn a sketch into polylines and check them exactly (segment-segment distance between different nets, segment-pad distance)."""
import torch, numpy as np, math
from pnr import *
torch.set_num_threads(1)
def segdist(a,b,c,d):
    """distance between segments ab and cd (broadcast); 0 if they cross"""
    def pt(p,q,r):
        v=r-q; t=((p-q)*v).sum(-1)/((v*v).sum(-1)+1e-12); t=t.clamp(0,1); return (p-q-t[...,None]*v).norm(dim=-1)
    m=torch.minimum(torch.minimum(pt(a,c,d),pt(b,c,d)),torch.minimum(pt(c,a,b),pt(d,a,b)))
    cr=lambda u,v:u[...,0]*v[...,1]-u[...,1]*v[...,0]
    d1=cr(b-a,c-a);d2=cr(b-a,d-a);d3=cr(d-c,a-c);d4=cr(d-c,b-c)
    x=(d1*d2<0)&(d3*d4<0)
    return m,x
def polylines(s):
    if s.dirty if hasattr(s,'dirty') else False: s.rebuild()
    s.rebuild(); out=[]
    where={}
    for e,l in s.lst.items():
        lo,hi=e; d=s.P[hi]-s.P[lo]; D=np.hypot(*d); n=len(l); a=s.R[lo]+C_+W_/2 if not s.isb[lo] else 0.75; b=s.R[hi]+C_+W_/2 if not s.isb[hi] else .75
        for k,x in enumerate(l):
            t=0.5 if n==1 and D<=a+b else (a+(D-a-b)*(k+(0.5 if n==1 else 0))/(1 if n==1 else n-1))/D
            if n==1: t=((a)+(D-b))/2/D
            where[x]=s.P[lo]+t*d
    for n,q in enumerate(s.seq):
        S,T=s.nets[n]; out.append(np.array([s.P[S]]+[where[(n,i)] for i in range(len(q))]+[s.P[T]]))
    return out
def realise(s,iters=600,tol=0.02,moves=None,verbose=False):
    PL=polylines(s); pts=[];nid=[];fix=[];seg=[]
    for n,p in enumerate(PL):
        # add midpoints for freedom
        q=[p[0]]
        for a,b in zip(p[:-1],p[1:]):
            m=max(1,int(np.hypot(*(b-a))//2.0))
            for k in range(1,m+1): q.append(a+(b-a)*k/m)
        b0=len(pts)
        for i,x in enumerate(q): pts.append(x);nid.append(n);fix.append(i in(0,len(q)-1))
        seg+=[(b0+i,b0+i+1) for i in range(len(q)-1)]
    X0=torch.tensor(np.array(pts),dtype=torch.float64); fix=torch.tensor(fix); seg=torch.tensor(seg); nid=torch.tensor(nid); X=X0.clone().requires_grad_(True)
    sn=nid[seg[:,0]]; I,J=torch.triu_indices(len(seg),len(seg),1); k=sn[I]!=sn[J]; I,J=I[k],J[k]
    npad=int((~s.isb).sum()); PP=torch.tensor(s.P[:npad]); own=torch.full((npad,),-1); 
    for n,(a,b) in enumerate(s.nets): own[a]=n;own[b]=n
    si=torch.arange(len(seg)).repeat_interleave(npad); pi=torch.arange(npad).repeat(len(seg)); k=sn[si]!=own[pi]; si,pi=si[k],pi[k]
    x0,y0,x1,y1=s.box; need_p=RP+C_+W_/2
    def terms(X,full=True):
        A,B=X[seg[:,0]],X[seg[:,1]]
        with torch.no_grad():
            mA=(A+B)/2; h=(A-B).norm(dim=1)/2; near=((mA[I]-mA[J]).norm(dim=1)-h[I]-h[J])<1.3; ii,jj=I[near],J[near]
            nearp=((mA[si]-PP[pi]).norm(dim=1)-h[si])<need_p+0.3; ss,pp=si[nearp],pi[nearp]
        d,x=segdist(A[ii],B[ii],A[jj],B[jj]); dp,_=segdist(A[ss],B[ss],PP[pp],PP[pp]+1e-9)
        return A,B,d,x,dp,ii,jj,ss,pp
    opt=torch.optim.Adam([X],lr=0.05); 
    for it in range(iters):
        A,B,d,x,dp,ii,jj,ss,pp=terms(X)
        E=2e-3*((A-B)**2).sum()+ (torch.relu(1.03-d)**2).sum()*2+(torch.relu(need_p+.03-dp)**2).sum()*2
        E=E+(torch.relu(x0+.75-X[~fix][:,0])**2+torch.relu(X[~fix][:,0]-x1+.75)**2+torch.relu(y0+.75-X[~fix][:,1])**2+torch.relu(X[~fix][:,1]-y1+.75)**2).sum()
        opt.zero_grad(); E.backward(); X.grad[fix]=0; opt.step()
        if it%50==49:
            for g in opt.param_groups: g['lr']*=0.85
        if it%25==24:
            with torch.no_grad():
                A,B,d,x,dp,ii,jj,ss,pp=terms(X); w=max(0,float((1-d).max()) if len(d) else 0,float((need_p-dp).max()) if len(dp) else 0); w=99 if bool(x.any()) else w
                if w<tol: break
    with torch.no_grad():
        A,B,d,x,dp,ii,jj,ss,pp=terms(X)
        badpairs=(d<1-tol)|x; badp=dp<need_p-tol
        con={n:set() for n in range(len(s.nets))}
        for a,b in zip(sn[ii[badpairs]].tolist(),sn[jj[badpairs]].tolist()): con[a].add(b);con[b].add(a)
        fail=set(sn[ss[badp]].tolist())
        for n in fail:
            for q in con[n]: con[q].discard(n)
            con[n]=set()
        k=len(fail)
        while True:
            w=max(con,key=lambda n:len(con[n]))
            if not con[w]: break
            for q in con[w]: con[q].discard(w)
            con[w]=set();k+=1
        worst=max(0,float((1-d).max()) if len(d) else 0,float((need_p-dp).max()) if len(dp) else 0)
    return dict(fail=k,worst=worst,cross=int(x.sum()),iters=it+1,X=X.detach().numpy(),seg=seg.numpy(),sn=sn.numpy(),len=float((A-B).norm(dim=1).sum()))

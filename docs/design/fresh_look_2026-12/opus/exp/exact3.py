"""Exact check: build polylines for a sketch, relax them, then test every clearance on the final polylines.
seg length <= 0.7 pitch; crossing pairs get a negative distance so that they are pushed apart again."""
import torch, numpy as np, math
from topo import C_,W_
from realise import segdist
def check(k,gs,segnet,own,iters=700,tol=.02,L0=.7):
    """k sketch, gs strands to lay, segnet[g] net id, own[f] net id of a feature (-1 none). Returns failing nets, worst gap error, polylines"""
    if not gs: return set(),0.0,None
    pts=[];fix=[];seg=[];sn=[]
    for g in gs:
        w=[k.P[k.nets[g][0]]]
        for i,e in enumerate(k.seq[g]):
            L=k.lst[e];j=L.index((g,i));m=len(L);lo,hi=e;D=np.hypot(*(k.P[hi]-k.P[lo]));a=k.R[lo]+.75 if not k.isb[lo] else .75;c=k.R[hi]+.75 if not k.isb[hi] else .75
            t=(a+(D-c))/2/D if m==1 else (a+max(0.2,D-a-c)*j/(m-1))/D
            if m>1 and D-a-c<0.2: t=(j+1)/(m+1)
            w.append(k.P[lo]+min(.98,max(.02,t))*(k.P[hi]-k.P[lo]))
        w.append(k.P[k.nets[g][1]]); z=[w[0]]
        for a,c in zip(w[:-1],w[1:]):
            m=max(1,int(math.ceil(np.hypot(*(c-a))/L0))); z+=[a+(c-a)*j/m for j in range(1,m+1)]
        b0=len(pts); pts+=z; fix+=[True]+[False]*(len(z)-2)+[True]; seg+=[(b0+i,b0+i+1) for i in range(len(z)-1)]; sn+=[segnet[g]]*(len(z)-1)
    X=torch.tensor(np.array(pts)).requires_grad_(True); fix=torch.tensor(fix); seg=torch.tensor(seg); sn=torch.tensor(sn)
    f=np.array(sorted({x for e in k.edges() for x in e if not k.isb[x]})); PP=torch.tensor(k.P[f]); need=torch.tensor(k.R[f]+C_+W_/2); ow=torch.tensor(np.asarray(own)[f])
    x0,y0,x1,y1=k.box; n=len(seg); I,J=torch.triu_indices(n,n,1); m=sn[I]!=sn[J]; I,J=I[m],J[m]; si=torch.arange(n).repeat_interleave(len(f)); pi=torch.arange(len(f)).repeat(n); m=sn[si]!=ow[pi]; si,pi=si[m],pi[m]
    opt=torch.optim.Adam([X],lr=.03)
    def dists():
        A,B=X[seg[:,0]],X[seg[:,1]]; d,x=segdist(A[ii],B[ii],A[jj],B[jj]); d=torch.where(x,-d-.05,d); dp,_=segdist(A[ss],B[ss],PP[pp],PP[pp]+1e-9); return A,B,d,x,dp
    for it in range(iters+1):
        if it%10==0:
            with torch.no_grad():
                A,B=X[seg[:,0]],X[seg[:,1]]; mA=(A+B)/2;h=(A-B).norm(dim=1)/2
                q=((mA[I]-mA[J]).norm(dim=1)-h[I]-h[J])<1.7; ii,jj=I[q],J[q]; q=((mA[si]-PP[pi]).norm(dim=1)-h[si])<need[pi]+.7; ss,pp=si[q],pi[q]
        A,B,d,x,dp=dists()
        if it%20==0 or it==iters:
            w=max(0,float((1-d.detach()).max()) if len(d) else 0,float((need[pp]-dp.detach()).max()) if len(dp) else 0)
            if w<tol or it==iters: break
        E=5e-3*((A-B)**2).sum()+2*(torch.relu(1.03-d)**2).sum()+2*(torch.relu(need[pp]+.03-dp)**2).sum(); Y=X[~fix]; lo=torch.tensor([x0+.75,y0+.75]); hi=torch.tensor([x1-.75,y1-.75]); E=E+(torch.relu(lo-Y)**2+torch.relu(Y-hi)**2).sum()
        opt.zero_grad();E.backward();X.grad[fix]=0;opt.step()
        if it%100==99:
            for g in opt.param_groups:g['lr']*=.8
    # final test against ALL pairs, not the neighbour list
    with torch.no_grad():
        A,B=X[seg[:,0]],X[seg[:,1]]; fail=[];worst=0.0
        for c in range(0,len(I),400000):
            i,j=I[c:c+400000],J[c:c+400000]; d,x=segdist(A[i],B[i],A[j],B[j]); d=torch.where(x,-d-.05,d); b=d<1-tol; worst=max(worst,float((1-d).max())); fail+=list(zip(sn[i[b]].tolist(),sn[j[b]].tolist()))
        dp,_=segdist(A[si],B[si],PP[pi],PP[pi]+1e-9); b=dp<need[pi]-tol; worst=max(worst,float((need[pi]-dp).max()) if len(dp) else 0)
        pf=set(sn[si[b]].tolist())
        Y=X[~fix]; 
    con={}
    for a,b in fail:
        if a in pf or b in pf: continue
        con.setdefault(a,set()).add(b);con.setdefault(b,set()).add(a)
    out=set(pf)
    while con:
        w=max(con,key=lambda q:len(con[q]))
        if not con[w]: break
        for q in con[w]: con[q].discard(w)
        con[w]=set(); out.add(w)
    return out,max(0,worst),(X.detach().numpy(),seg.numpy(),sn.numpy())
def feature_gaps(k,own,part,tol=.02):
    bad=set();f=sorted({x for e in k.edges() for x in e if not k.isb[x]}); P=k.P[f]; D=np.hypot(*(P[:,None]-P[None]).transpose(2,0,1)); g=k.R[f][:,None]+k.R[f][None]+C_-D
    for a,b in zip(*np.where(np.triu(g>tol,1))):
        a,b=f[a],f[b]
        if part[a]!=part[b] and (own[a]<0 or own[a]!=own[b]): bad.add(int(max(own[a],own[b])))
    return bad
def check1(s):
    own=np.full(len(s.P),-1)
    for n,(a,b) in enumerate(s.nets): own[a]=n;own[b]=n
    gs=[n for n in range(len(s.nets)) if s.seq[n] is not None]; f,w,p=check(s,gs,list(range(len(s.nets))),own); f|={n for n in range(len(s.nets)) if s.seq[n] is None}
    f|=feature_gaps(s,own,s.part); return len(f),w,p
def check_multi(b):
    own=np.full(len(b.S[0].P),-1); f=set();w=0
    for n,(a,c) in enumerate(b.nets): own[a]=n;own[c]=n
    for n,v in b.vias.items(): own[v]=n
    for k in b.S:
        gs=[g for g in range(len(k.nets)) if k.seq[g] is not None]; ff,ww,k.poly=check(k,gs,[g//3 for g in range(len(k.nets))],own); f|=ff|feature_gaps(k,own,b.part); w=max(w,ww)
    f|={n for n in range(b.M) if all(k.seq[g] is None for k in b.S for g in range(3*n,3*n+3))}
    return len(f),w

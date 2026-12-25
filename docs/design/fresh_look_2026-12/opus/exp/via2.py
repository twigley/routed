"""Two layers with vias. A via is one more movable 'part' with one pad on both layers. Features have one global index."""
import sys
from main1 import *; from exact3 import check_multi, segdist
import torch, heapq, math, copy
from scipy.spatial import Delaunay
RV=0.5   # via pad radius (diameter = 1 pitch)
class SK(Sketch):
    def __init__(s,P,R,isb,use,nseg,part):
        s.P=P.copy(); s.R=R; s.isb=isb; s.part=part; s.nets=[(-9,-9)]*nseg; s.seq=[None]*nseg; s.lst={}; s.hist={}; s.tri=set(); s.opp={}; s.dirty=False; s.dirtyE=True
        for t in Delaunay(P[use]).simplices:
            t=tuple(int(use[i]) for i in t)
            if abs(s.cross(*t))>1e-9: s._add(t)
        s.act=set(use)
    def strandpos(s,e,k): n=len(s.lst[e]); t=(k+1)/(n+1); return s.P[e[0]]*(1-t)+s.P[e[1]]*t
    def slotpos(s,e,k): n=len(s.lst.get(e,[])); t=(k+.5)/(n+1); return s.P[e[0]]*(1-t)+s.P[e[1]]*t
    def chords(s,t):
        """strand pieces inside triangle t: (n, j, X, Y): between seq items j-1 and j; X,Y = ('e',edge)|('v',vertex)"""
        E3=[ek(t[0],t[1]),ek(t[1],t[2]),ek(t[2],t[0])]; out=set()
        for e in E3:
            w=[x for x in t if x not in e][0]
            for n,i in s.lst.get(e,[]):
                q=s.seq[n]; S,T=s.nets[n]
                for j in(i,i+1): # piece j joins item j-1 and item j
                    X=('v',S) if j==0 else ('e',q[j-1]); Y=('v',T) if j==len(q) else ('e',q[j]); O=Y if j==i+1 else X
                    if (O[0]=='v' and O[1]==w) or (O[0]=='e' and O[1]!=e and O[1] in E3): out.add((n,j,X,Y))
        return out
    def _pt(s,n,j,X,end):
        if X[0]=='v': return s.P[X[1]]
        i=j-1 if end==0 else j; e=X[1]; return s.strandpos(e,s.lst[e].index((n,i)))
    def tarr(s):
        T=np.array(sorted(s.tri)); return T,s.P[T[:,0]],s.P[T[:,1]],s.P[T[:,2]]
    def locate(s,c,cache=None):
        T,A,B,C=cache or s.tarr(); cr=lambda u,v:u[:,0]*v[:,1]-u[:,1]*v[:,0]
        ok=(cr(B-A,c-A)>0)&(cr(C-B,c-B)>0)&(cr(A-C,c-C)>0); k=np.flatnonzero(ok); return tuple(int(x) for x in T[k[0]]) if len(k) else None
    def sides(s,t,c):
        """for each chord in t: the corners on the other side from c, and the chord's side sign for c"""
        out=[]
        for n,j,X,Y in s.chords(t):
            p,q=s._pt(n,j,X,0),s._pt(n,j,Y,1); d=q-p; sg=lambda z:d[0]*(z[1]-p[1])-d[1]*(z[0]-p[0])
            sc=sg(c); sep=[x for x in t if not(X==('v',x) or Y==('v',x)) and sg(s.P[x])*sc<0]; out.append((n,j,X,Y,sep,sg,sc))
        return out
    def region_of(s,t,c,sr,cr_):
        sd=s.sides(t,c)
        for (e,k),r in sr.items():
            p=s.slotpos(e,k)
            if all(sg(p)*sc>0 for *_,sg,sc in sd): return r,sd
        for x,r in cr_.items():
            if r is not None and all(sg(s.P[x])*sc>0 for *_,sg,sc in sd): return r,sd
        return None,sd
    def insert(s,v,c):
        t=s.locate(c); assert t is not None
        sd=s.sides(t,c); add={}
        for n,j,X,Y,sep,sg,sc in sd:
            if len(sep)==2:
                x0=[x for x in sep if X[0]=='e' and x in X[1]]; 
                f=x0[0] if len(x0)==1 else sep[0]; g=[x for x in sep if x!=f][0]; new=[ek(v,f),ek(v,g)]
            else: new=[ek(v,x) for x in sep]
            add.setdefault(n,{})[j]=new
        s.P[v]=c; s.act.add(v); a,b,d=t; s._del(a,b,d)
        for x in((a,b,v),(b,d,v),(d,a,v)): s._add(x)
        for n,m in add.items():
            q=s.seq[n]; new=[]
            for j in range(len(q)+1):
                new+=m.get(j,[]); 
                if j<len(q): new.append(q[j])
            s.seq[n]=new
        s.dirty=s.dirtyE=True; s.rebuild()
    def remove(s,v):
        while True:
            nb=[w for (u,w) in list(s.opp) if u==v]
            if len(nb)==3: break
            done=False
            for w in nb:
                if (v,w) not in s.opp or (w,v) not in s.opp: continue
                a,b=s.opp[(v,w)],s.opp[(w,v)]
                if s.cross(a,b,w)>1e-9 and s.cross(b,a,v)>1e-9: s.flip(v,w); done=True; break
            assert done,'no flip'
        a=nb[0]; b=s.opp[(v,a)]; c=[x for x in nb if x not in(a,b)][0]
        s._del(v,a,b); s._del(v,b,c); s._del(v,c,a); s._add((a,b,c)); s.act.discard(v)
        for n,q in enumerate(s.seq):
            if q: s.seq[n]=[e for e in q if v not in e]
        s.dirty=s.dirtyE=True; s.rebuild()
class Bd:
    def __init__(s,L,half,smd,xy,rot,nets,B,seed=0):
        """smd[i]: layer of the part's pads (0/1) or -1 for through-hole"""
        s.L,s.half,s.rot,s.nets,s.B=L,half,rot,nets,B; s.n=len(L); M=len(nets); s.M=M; s.nv=2*M; p=pads(L,xy,rot); b=bpts(B); s.np=len(p); s.v0=s.np+len(b)
        P=np.r_[p,b,np.zeros((s.nv,2))]; R=np.r_[np.full(s.np,RP),np.zeros(len(b)),np.full(s.nv,RV)]; isb=np.r_[np.zeros(s.np,bool),np.ones(len(b),bool),np.zeros(s.nv,bool)]
        s.part=np.r_[np.repeat(np.arange(s.n),[len(l) for l in L]),np.full(len(b),-1),s.n+np.arange(s.nv)]
        s.pl=np.repeat(smd,[len(l) for l in L]); s.xy=np.r_[xy,np.zeros((s.nv,2))]; s.S=[]
        for l in(0,1):
            use=[i for i in range(s.np) if s.pl[i] in(-1,l)]+list(range(s.np,s.v0)); k=SK(P,R,isb,np.array(use),3*M,s.part); k.box=(0,0,B,B); s.S.append(k)
        s.rng=np.random.default_rng(seed); s.vias={}; s.off=np.r_[pads(L,np.zeros((s.n,2)),rot),np.zeros((len(b),2)),np.zeros((s.nv,2))]
        s.H=np.array([h if r%2==0 else h[::-1] for h,r in zip(half,rot)])
    def rip(s,n):
        for k in s.S:
            for g in range(3*n,3*n+3):
                if k.seq[g] is not None: k.rip(g); k.nets[g]=(-9,-9)
        for v in s.vias.pop(n,[]):
            for k in s.S: k.remove(v); k.lawson(); k.rebuild()
    def sites(s,m=140):
        c=s.rng.uniform(1.3,s.B-1.3,(m*3,2)); f=np.array(sorted((s.S[0].act|s.S[1].act)-set(range(s.np,s.v0)))); d=np.hypot(*(c[:,None]-s.S[0].P[f][None]).transpose(2,0,1))-s.S[0].R[f][None]
        return c[(d.min(1)>RV+0.25)][:m]
    def route(s,n,pres,viac=4.0,maxv=2):
        S,T=s.nets[n]; reg=[{},{}];byreg=[{},{}];e2t=[{},{}];edges=[None,None];used=[None,None]; st=[]
        for l,k in enumerate(s.S):
            for t in k.tri:
                r=reg[l][t]=k.regions(t)
                for nd,q in r[0].items(): byreg[l].setdefault((t,q),[]).append(nd)
                for u,v in((t[0],t[1]),(t[1],t[2]),(t[2],t[0])): e2t[l].setdefault(ek(u,v),[]).append(t)
            used[l]={ek(*k.nets[g]) for g in range(len(k.nets)) if k.seq[g] is not None and len(k.seq[g])==0}
        def price(l,e):
            k=s.S[l]
            if (k.isb[e[0]] and k.isb[e[1]]) or e in used[l]: return None
            over=max(0.0,k.need(e,len(k.lst.get(e,[]))+1)-k.dist(e))
            if over and k.part[e[0]]==k.part[e[1]]: over*=8
            return .3+pres*over+(k.hist.get(e,0) if over else 0)
        C=s.sites(); info=[]; bysite={}
        if maxv:
            ca=[k.tarr() for k in s.S]
            for i,c in enumerate(C):
                row=[];pr=0
                for l,k in enumerate(s.S):
                    t=k.locate(c,ca[l]); 
                    if t is None: break
                    r,sd=k.region_of(t,c,*reg[l][t])
                    if r is None: break
                    row.append((t,r))
                    for x in t:
                        m=sum(x in q[4] for q in sd); d=np.hypot(*(k.P[x]-c)); pr+=pres*max(0,RV+k.R[x]+(m+1)*C_+m*W_-d)*(0 if k.isb[x] else 1)
                if len(row)==2:
                    info.append((c,row,pr)); 
                    for l in(0,1): bysite.setdefault((l,)+row[l],[]).append(len(info)-1)
        D={};prv={};h=[];ctr=0;best=(math.inf,None)
        def relax(l,key,frm,d0,p0,nv,ft):
            nonlocal ctr,best
            t,r=key; k=s.S[l]
            # target corner in this region
            if T in t and reg[l][t][1].get(T)==r and (T in k.act):
                if not(frm[0]=='e' and T in frm[3]):
                    ok=True
                    if frm[0]!='e': # start or via lies in/at the same triangle
                        ok=True
                    dd=d0+math.dist(p0,k.P[T])
                    if ok and dd<best[0]: best=(dd,frm)
            for e,q in byreg[l].get(key,[]):
                nd=('e',nv,l,e,q)
                if nd==frm: continue
                if frm[0]=='S' and S in e: continue
                pr=price(l,e)
                if pr is None: continue
                p=k.slotpos(e,q); d=d0+math.dist(p0,p)+pr
                if d<D.get(nd,math.inf)-1e-12: D[nd]=d;prv[nd]=frm;ctr+=1;heapq.heappush(h,(d,ctr,nd,t))
            if nv<maxv:
                for i in bysite.get((l,t,r),[]):
                    c,row,pr=info[i]; nd=('c',nv+1,1-l,i); d=d0+math.dist(p0,c)+viac+pr
                    if d<D.get(nd,math.inf)-1e-12: D[nd]=d;prv[nd]=frm;ctr+=1;heapq.heappush(h,(d,ctr,nd,None))
        for l,k in enumerate(s.S):
            if S in k.act:
                for t in k.tri:
                    if S in t and reg[l][t][1][S] is not None: relax(l,(t,reg[l][t][1][S]),('S',0,l),0.0,k.P[S],0,None)
        while h:
            d,_,nd,frt=heapq.heappop(h)
            if d>D[nd]: continue
            if d>=best[0]: break
            if nd[0]=='e':
                _,nv,l,e,q=nd; p=s.S[l].slotpos(e,q)
                for t in e2t[l][e]:
                    if t!=frt: relax(l,(t,reg[l][t][0][(e,q)]),nd,d,p,nv,frt)
            else:
                _,nv,l,i=nd; relax(l,info[i][1][l],nd,d,info[i][0],nv,None)
        if best[1] is None: return math.inf
        path=[];nd=best[1]
        while nd[0]!='S': path.append(nd);nd=prv[nd]
        path.append(nd); path.reverse()
        # lay the slots of each run first, then add the vias (each via cuts its net into two runs)
        l=path[0][2]; runs=[[l,[]]]; sites=[]
        for nd in path[1:]:
            if nd[0]=='e': runs[-1][1].append((nd[3],nd[4]))
            else: sites.append(info[nd[3]][0]); runs.append([nd[2],[]])
        return best[0],runs,sites
    def lay(s,n,runs,sites):
        """Put the runs in. Vias go in first (position fixes their place between strands), then each run is routed in its own layer along its slots."""
        vs=[]
        for i,c in enumerate(sites):
            v=s.v0+2*n+i; vs.append(v); s.xy[s.n+2*n+i]=c
            for k in s.S: k.insert(v,np.array(c))
        s.vias[n]=vs; pts=[s.nets[n][0]]+vs+[s.nets[n][1]]
        return [(3*n+i,pts[i],pts[i+1],runs[i][0]) for i in range(len(runs))]
    def connect(s,n,pres):
        r=s.route(n,pres)
        if r==math.inf: return False
        c,runs,sites=r; segs=s.lay(n,runs,sites); ok=True
        for g,a,b,l in segs:   # exact slots changed when the vias went in, so each run is routed again in its layer
            k=s.S[l]; k.nets[g]=(a,b)
            if k.route(g,pres)==math.inf or k.seq[g] is None: ok=False; k.seq[g]=None
            else: k.rebuild()
        for k in s.S: k.lawson(); k.rebuild()
        if not ok: s.rip(n)
        return ok
    def tot(s): return sum(total(k) for k in s.S)
    def negotiate(s,iters,pres):
        order=list(range(s.M))
        for it in range(iters):
            s.rng.shuffle(order); bad=[{e for v,e,c in k.violations()} for k in s.S]; todo=[]
            for n in order:
                laid=[(k,g,b) for k,b in zip(s.S,bad) for g in range(3*n,3*n+3) if k.seq[g] is not None]
                if not laid or any(any(e in b for e in k.seq[g]) for k,g,b in laid) or any(any(v in e for e in b) for v in s.vias.get(n,[]) for b in bad): todo.append(n)
            if not todo: return
            for n in todo: s.rip(n); s.connect(n,pres)
            for k in s.S:
                for x,e,c in k.violations():
                    if c>0: k.hist[e]=k.hist.get(e,0)+x
            pres*=1.4
    def gap(s,steps=150,margin=.12,maxstep=.15,fixed=False):
        N=s.n+s.nv; vel=np.zeros((N,2)); C=[None,None]
        for k in s.S: k.dirtyE=True
        B=s.B; n=s.n
        for st in range(steps):
            F=np.zeros((N,2)); score=0
            for q,k in enumerate(s.S):
                if k.dirtyE or st%10==0:
                    c=k.counts(); E=np.array([e for e in k.edges() if not(k.isb[e[0]] and k.isb[e[1]])]); cnt=np.array([c.get(tuple(e),0) for e in E]); need=k.R[E].sum(1)+(cnt+1)*C_+cnt*W_+margin
                    c2=k.cuts2()
                    if c2: E2=np.array([x[0] for x in c2]); k2=np.array([x[1] for x in c2]); E=np.r_[E,E2]; need=np.r_[need,k.R[E2].sum(1)+(k2+1)*C_+k2*W_+margin]
                    sw=k.isb[E[:,0]]; E[sw]=E[sw][:,::-1]; isB=k.isb[E[:,1]]; same=s.part[E[:,0]]==s.part[E[:,1]]; Bp=k.P[E[:,1]]
                    onx=isB&((Bp[:,0]<1e-9)|(Bp[:,0]>B-1e-9)); ony=isB&((Bp[:,1]<1e-9)|(Bp[:,1]>B-1e-9)); co=onx&ony; C[q]=(E,need,isB,same,onx&~co,ony&~co); k.dirtyE=False
                E,need,isB,same,onx,ony=C[q]; d=k.P[E[:,0]]-k.P[E[:,1]]; d[onx,1]=0; d[ony,0]=0; ln=np.hypot(d[:,0],d[:,1])+1e-12; v=np.maximum(0,need-ln); v[same]=0; score+=v.sum(); f=(v/ln)[:,None]*d
                np.add.at(F,s.part[E[:,0]],f); j=~isB; np.add.at(F,s.part[E[j,1]],-f[j])
            xy=s.xy[:n]; dx=xy[:,None]-xy[None]; o=s.H[:,None]+s.H[None]-np.abs(dx); i,j=np.where((o>0).all(2)&~np.eye(n,dtype=bool)); ov=0.0
            for a,b in zip(i,j):
                ax=int(np.argmin(o[a,b])); F[a,ax]+=o[a,b,ax]*(1 if dx[a,b,ax]>=0 else -1); ov=max(ov,o[a,b,ax])
            eL=np.maximum(0,s.H-xy); eR=np.maximum(0,xy+s.H-B); F[:n]+=eL-eR; ov=max(ov,eL.max(),eR.max())
            if fixed: F[:n]=0; ov=0
            if score+5*ov<1e-3: break
            vel=.8*vel+.25*F; m=np.abs(vel).max()
            if m>maxstep: vel*=maxstep/m
            a=1.0
            for _ in range(8):
                nx=s.xy+a*vel; old=[k.P.copy() for k in s.S]; Q=s.part>=0; ok=True
                for k in s.S: k.P[Q]=s.off[Q]+nx[s.part[Q]]
                if all(k.valid() for k in s.S):
                    s.xy=nx
                    for k in s.S: k.lawson()
                    break
                for k,p in zip(s.S,old): k.P=p
                a*=.5
            else: vel[:]=0
        for k in s.S:
            if k.dirty: k.rebuild()
        return ov
    def solve(s,rounds=8,fixed=False,verbose=False):
        best=(1e9,); 
        for r in range(rounds):
            s.negotiate(3,1.3**r); ov=s.gap(fixed=fixed); un=sum(all(k.seq[g] is None for k in s.S for g in range(3*n,3*n+3)) for n in range(s.M)); t=s.tot()+5*max(0,ov-.02)+3*un
            if verbose: print('   round',r,'score',round(t,2),'unrouted',un,'vias',sum(map(len,s.vias.values())),flush=True)
            if t<best[0]-1e-6: best=(t,copy.deepcopy(s),un)
            if t<1e-3: break
        return best
def exact(b,iters=500,tol=.02):
    """polylines per layer, with true clearances to pads, vias and other nets' tracks"""
    fail=set();worst=0
    for k in b.S:
        gs=[g for g in range(len(k.nets)) if k.seq[g] is not None]
        if not gs: continue
        pts=[];fix=[];seg=[];sn=[]
        for g in gs:
            q=k.seq[g]; w=[k.P[k.nets[g][0]]]
            for i,e in enumerate(q):
                L=k.lst[e];j=L.index((g,i));m=len(L);lo,hi=e;D=np.hypot(*(k.P[hi]-k.P[lo]));a=k.R[lo]+.75 if not k.isb[lo] else .75;c=k.R[hi]+.75 if not k.isb[hi] else .75
                t=(a+(D-c))/2/D if m==1 else (a+max(0.2,D-a-c)*j/(m-1))/D
                w.append(k.P[lo]+min(.98,max(.02,t))*(k.P[hi]-k.P[lo]))
            w.append(k.P[k.nets[g][1]]); z=[w[0]]
            for a,c in zip(w[:-1],w[1:]):
                m=max(1,int(np.hypot(*(c-a))//2)); z+=[a+(c-a)*j/m for j in range(1,m+1)]
            b0=len(pts); pts+=z; fix+=[True]+[False]*(len(z)-2)+[True]; seg+=[(b0+i,b0+i+1) for i in range(len(z)-1)]; sn+=[g//3]*(len(z)-1)
        X=torch.tensor(np.array(pts)).requires_grad_(True); fix=torch.tensor(fix); seg=torch.tensor(seg); sn=torch.tensor(sn)
        f=np.array(sorted(x for x in k.act if not k.isb[x])); PP=torch.tensor(k.P[f]); need=torch.tensor(k.R[f]+.75); own=np.full(len(k.P),-1)
        for n,(a,c) in enumerate(b.nets): own[a]=n;own[c]=n
        for n,v in b.vias.items(): own[v]=n
        ow=torch.tensor(own[f]); I,J=torch.triu_indices(len(seg),len(seg),1); m=sn[I]!=sn[J]; I,J=I[m],J[m]; si=torch.arange(len(seg)).repeat_interleave(len(f)); pi=torch.arange(len(f)).repeat(len(seg)); m=sn[si]!=ow[pi]; si,pi=si[m],pi[m]
        opt=torch.optim.Adam([X],lr=.05)
        for it in range(iters+1):
            A,Bb=X[seg[:,0]],X[seg[:,1]]
            with torch.no_grad():
                mA=(A+Bb)/2;h=(A-Bb).norm(dim=1)/2; q=((mA[I]-mA[J]).norm(dim=1)-h[I]-h[J])<1.3; ii,jj=I[q],J[q]; q=((mA[si]-PP[pi]).norm(dim=1)-h[si])<need[pi]+.3; ss,pp=si[q],pi[q]
            d,x=segdist(A[ii],Bb[ii],A[jj],Bb[jj]); dp,_=segdist(A[ss],Bb[ss],PP[pp],PP[pp]+1e-9)
            if it%25==0 or it==iters:
                w=max(0,float((1-d).max()) if len(d) else 0,float((need[pp]-dp).max()) if len(dp) else 0)
                if (w<tol and not bool(x.any())) or it==iters: break
            E=2e-3*((A-Bb)**2).sum()+2*(torch.relu(1.03-d)**2).sum()+2*(torch.relu(need[pp]+.03-dp)**2).sum(); Y=X[~fix]; E=E+(torch.relu(.75-Y)**2+torch.relu(Y-b.B+.75)**2).sum()
            opt.zero_grad();E.backward();X.grad[fix]=0;opt.step()
            if it%50==49:
                for g in opt.param_groups:g['lr']*=.85
        worst=max(worst,w); bad=(d<1-tol)|x; fail|={max(a,c) for a,c in zip(sn[ii[bad]].tolist(),sn[jj[bad]].tolist())}|set(sn[ss[dp<need[pp]-tol]].tolist())
        k.poly=(X.detach().numpy(),seg.numpy(),sn.numpy())
        # pad and via spacing
        for a in range(len(f)):
            for c in range(a):
                if b.part[f[a]]!=b.part[f[c]] and own[f[a]]!=own[f[c]]:
                    g=k.R[f[a]]+k.R[f[c]]+C_-np.hypot(*(k.P[f[a]]-k.P[f[c]]))
                    if g>tol: worst=max(worst,g); fail.add(int(max(own[f[a]],own[f[c]])))
    return len(fail),worst
def netlist(nic,nchip,M,seed,loc=.4):
    L,half=make(nic,nchip,seed); r=np.random.default_rng(seed+500); part=np.repeat(np.arange(len(L)),[len(l) for l in L]); z=r.uniform(0,1,(len(L),2)); free=list(range(len(part))); nets=[]; r.shuffle(free)
    while len(free)>1 and len(nets)<M:
        a=free.pop(); c=[f for f in free if part[f]!=part[a]]
        if not c: break
        w=np.exp(-np.hypot(*(z[part[c]]-z[part[a]]).T)/loc); q=int(r.choice(c,p=w/w.sum())); free.remove(q); nets.append((int(a),q))
    return L,half,nets
if __name__=="__main__":
    mode=sys.argv[4]; NIC,NCH=(12,8) if len(sys.argv)<6 else (int(sys.argv[5]),int(sys.argv[6]))
    for seed in range(int(sys.argv[1]),int(sys.argv[2])):
        L,half,nets=netlist(NIC,NCH,int(sys.argv[3]),seed); area=(4*half[:,0]*half[:,1]).sum()
        smd=np.full(len(L),0) if mode=='smd' else np.where(np.arange(len(L))<6,0,-1)
        for u in(.35,.45):
            B=round(math.sqrt(area/u)); xy,rot,c=anneal(L,half,nets,B,mar=.8,wx=2,seed=seed,steps=600000)
            out=[]
            for fixed in(True,False):
                t=time.time(); b=Bd(L,half,smd,xy,rot,nets,B); sc,q,un=b.solve(fixed=fixed); t=time.time()-t; e=check_multi(q); mv=np.hypot(*(q.xy[:q.n]-xy).T)
                out.append(f"{'fixed' if fixed else 'moved'}: score {sc:.2f} unrouted {un} vias {sum(map(len,q.vias.values()))} exactfail {e[0]} worst {e[1]:.2f} ({t:.0f}s)"+('' if fixed else f' move mean {mv.mean():.2f} max {mv.max():.2f}'))
            print(f"V {mode} seed {seed} nets {len(nets)} util {u} B {B} | "+' | '.join(out),flush=True)

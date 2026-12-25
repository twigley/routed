"""Topological sketch on a triangulation of pads, single layer. Units: 1 = track pitch (width 0.5 + clearance 0.5).
A net is stored as the list of triangulation edges that it crosses. No track geometry is stored anywhere."""
import os
os.environ.setdefault("OMP_NUM_THREADS","4")
import numpy as np, heapq, math
from scipy.spatial import Delaunay
W_,C_=0.5,0.5
ek=lambda a,b:(a,b) if a<b else (b,a)

class Sketch:
    def __init__(s,P,R,isb,nets,edgept=None):
        """P points, R radii, isb = boundary flag, nets=[(pad,pad)]"""
        s.P=np.array(P,float); s.R=np.array(R,float); s.isb=np.array(isb,bool); s.nets=list(nets)
        s.tri=set(); s.opp={}
        # tiny jitter avoids degenerate cases
        for t in Delaunay(s.P).simplices:
            t=tuple(int(i) for i in t)
            if abs(s.cross(*t))>1e-9: s._add(t)
        s.seq=[None]*len(nets); s.lst={}   # edge -> ordered [(net,occ)] from low vertex to high vertex
        s.hist={}; s.part=None; s.dirty=False
    def _add(s,t):
        a,b,c=t
        if s.cross(a,b,c)<0: b,c=c,b
        s.tri.add(s.canon(a,b,c))
        for u,v,w in((a,b,c),(b,c,a),(c,a,b)): s.opp[(u,v)]=w
    def _del(s,a,b,c):
        s.tri.discard(s.canon(a,b,c))
        for e in((a,b),(b,c),(c,a)): s.opp.pop(e,None)
    @staticmethod
    def canon(a,b,c):
        m=min(a,b,c)
        return (a,b,c) if m==a else ((b,c,a) if m==b else (c,a,b))
    def cross(s,a,b,c):
        P=s.P; return (P[b,0]-P[a,0])*(P[c,1]-P[a,1])-(P[b,1]-P[a,1])*(P[c,0]-P[a,0])
    def edges(s): return {ek(u,v) for (u,v) in s.opp}
    def need(s,e,n):
        a,b=e
        if s.isb[a] and s.isb[b]: return 0.0
        rb=s.R[a]+s.R[b]
        return rb+(n+1)*C_+n*W_
    def dist(s,e):
        a,b=e; d=s.P[a]-s.P[b]
        if s.isb[a]!=s.isb[b]:
            q,p=(a,b) if s.isb[a] else (b,a)
            # distance to the board side on which the boundary point lies (corners: straight distance)
            (x0,y0,x1,y1)=s.box; on=[abs(s.P[q,0]-x0)<1e-9,abs(s.P[q,0]-x1)<1e-9,abs(s.P[q,1]-y0)<1e-9,abs(s.P[q,1]-y1)<1e-9]
            if sum(on)==1:
                return abs(d[0]) if (on[0] or on[1]) else abs(d[1])
        return math.hypot(*d)
    def counts(s):
        c={}
        for q in s.seq:
            if q:
                for e in q: c[e]=c.get(e,0)+1
        return c
    def cuts2(s):
        """second ring: for each edge (u,v) with far corners a,b, how many strands cross the straight cut a-b"""
        c={}
        def add(E): c[E]=c.get(E,0)+1
        for n,q in enumerate(s.seq):
            if q is None: continue
            S,T=s.nets[n]
            if not q: add(ek(S,T)); continue
            ev=[(None,S)]+[(e,None) for e in q]+[(None,T)]
            for (e,x),(f,y) in zip(ev[:-1],ev[1:]):
                if e is not None and f is not None:
                    a=(set(e)&set(f)).pop(); add(ek(*[z for z in e+f if z!=a]))   # arc round corner a
                else:
                    w,g=(x,f) if e is None else (y,e); add(ek(w,g[0])); add(ek(w,g[1]))
            for i,E in enumerate(q):
                p,z=ev[i],ev[i+2]; sd=[]
                for o in(p,z):
                    if o[0] is None: sd.append(None)           # starts at a or b
                    else: sd.append((set(o[0])&set(E)).pop())
                if None not in sd and sd[0]!=sd[1]: add(E)
        out=[]
        for (u,v),k in c.items():
            a,b=s.opp.get((u,v)),s.opp.get((v,u))
            if a is None or b is None or s.isb[a] or s.isb[b]: continue
            if s.cross(a,b,v)<=1e-9 or s.cross(b,a,u)<=1e-9: continue
            out.append((ek(a,b),k,(u,v)))
        return out
    def viol2(s):
        out=[]
        for (a,b),k,E in s.cuts2():
            d=s.need((a,b),k)-math.hypot(*(s.P[a]-s.P[b]))
            if d>1e-6: out.append((d,E,k))
        return out
    def violations(s):
        c=s.counts(); out=[]
        for e in s.edges():
            v=s.need(e,c.get(e,0))-s.dist(e)
            if v>1e-6 and not(s.isb[e[0]] and s.isb[e[1]]): out.append((v,e,c.get(e,0)))
        return sorted(out,reverse=True)
    # ---------- flips: keep the homotopy class of every net while the pads move ----------
    def flip(s,u,v):
        a=s.opp[(u,v)]; b=s.opp[(v,u)]   # triangles (u,v,a) and (v,u,b)
        s._del(u,v,a); s._del(v,u,b)
        for t in((a,b,v),(b,a,u)):
            s.tri.add(s.canon(*t))
            x,y,z=t
            for p,q,w in((x,y,z),(y,z,x),(z,x,y)): s.opp[(p,q)]=w
        E=ek(u,v);N=ek(a,b); Us={ek(u,a),ek(u,b)}; Vs={ek(v,a),ek(v,b)}
        for n,q in enumerate(s.seq):
            if q is None: continue
            S,T=s.nets[n]
            if not(E in q or any(e in Us or e in Vs for e in q) or (S in(u,v,a,b) and T in(u,v,a,b))): continue
            ev=[('v',S)]+[('e',e) for e in q]+[('v',T)]
            def side(x):
                k,o=x
                if k=='v': return 'u' if o==u else 'v' if o==v else 'd' if o in(a,b) else None
                return 'u' if o in Us else 'v' if o in Vs else 'E' if o==E else None
            out=[];i=0
            new=[]
            for i in range(len(ev)-1):
                x,y=ev[i],ev[i+1]; sx,sy=side(x),side(y)
                if x[0]=='e' and x[1]!=E: new.append(x[1])
                if x[1]==E and x[0]=='e': continue
                # piece from x to y (or over E to next) that lies in the quad?
                if y==('e',E):
                    z=ev[i+2]; sz=side(z)
                    if {sx,sz}=={'u','v'}: new.append(N)
                elif s._inquad(x,y,u,v,a,b,Us,Vs):
                    if {sx,sy}=={'u','v'}: new.append(N)
            s.seq[n]=new
    def _inquad(s,x,y,u,v,a,b,Us,Vs):
        """piece x->y used old triangle (u,v,a) or (v,u,b)?"""
        def tri(o):
            k,z=o
            if k=='v': return {0:z in(u,v,a),1:z in(u,v,b)}
            return {0:z in(ek(u,a),ek(v,a)),1:z in(ek(u,b),ek(v,b))}
        X,Y=tri(x),tri(y)
        if x[0]=='v' and y[0]=='v': # direct along an edge
            return (x[1] in(u,v,a,b)) and (y[1] in(u,v,a,b)) and {x[1],y[1]}=={u,v}
        return (X[0] and Y[0]) or (X[1] and Y[1])
    def lawson(s,maxf=5000):
        st=list(s.edges()); n=0; P=s.P
        while st and n<maxf:
            u,v=st.pop()
            if (u,v) not in s.opp or (v,u) not in s.opp: continue
            a,b=s.opp[(u,v)],s.opp[(v,u)]
            pa,pb,pu,pv=P[a],P[b],P[u],P[v]
            def cot(o,p,q):
                x=p-o;y=q-o; return (x@y)/(abs(x[0]*y[1]-x[1]*y[0])+1e-15)
            if cot(pa,pu,pv)+cot(pb,pu,pv)<-1e-7:
                if s.cross(a,b,v)<=1e-12 or s.cross(b,a,u)<=1e-12: continue
                s.flip(u,v); n+=1; s.dirty=True; s.dirtyE=True
                st+=[ek(u,a),ek(u,b),ek(v,a),ek(v,b)]
        return n
    def valid(s): return all(s.cross(*t)>1e-9 for t in s.tri)
    # ---------- order of strands on each edge, rebuilt from the sequences ----------
    def rebuild(s):
        import functools
        occ={}
        for n,q in enumerate(s.seq):
            if q:
                for i,e in enumerate(q): occ.setdefault(e,[]).append((n,i))
        def walk(n,i,d):
            q=s.seq[n]; j=i+d
            while 0<=j<len(q): yield ('e',q[j]); j+=d
            yield ('v',s.nets[n][1] if d>0 else s.nets[n][0])
        def crossdir(n,i,e):
            """+1 if strand goes on (in +seq direction) into the triangle left of (lo,hi)"""
            q=s.seq[n]; nx=('e',q[i+1]) if i+1<len(q) else ('v',s.nets[n][1])
            lo,hi=e; w=s.opp.get((lo,hi)); 
            inL=(nx[1] in(ek(lo,w),ek(hi,w))) if nx[0]=='e' and w is not None else (nx[1]==w)
            w2=s.opp.get((hi,lo)); inR=(nx[1] in(ek(lo,w2),ek(hi,w2))) if nx[0]=='e' and w2 is not None else (nx[1]==w2)
            if inL and inR:
                pv=('e',q[i-1]) if i>0 else ('v',s.nets[n][0])
                pL=(pv[1] in(ek(lo,w),ek(hi,w))) if pv[0]=='e' else pv[1]==w
                return -1 if pL else 1
            return 1 if inL else -1
        def cmp(x,y,e):
            for side in(1,-1):
                dx=crossdir(*x,e)*side; dy=crossdir(*y,e)*side
                lo,hi=e; a,b=(lo,hi) if side==1 else (hi,lo) # triangle left of a->b
                gx,gy=walk(*x,dx),walk(*y,dy)
                while True:
                    w=s.opp.get((a,b)); ox=next(gx,None);oy=next(gy,None)
                    if w is None or ox is None or oy is None: break
                    def pos(o): # position along a -> w -> b
                        if o==('e',ek(a,w)): return 0
                        if o==('v',w): return 1
                        if o==('e',ek(w,b)): return 2
                        return None
                    px,py=pos(ox),pos(oy)
                    if px is None or py is None: break
                    if px!=py:
                        r=-1 if px<py else 1
                        return r if side==1 else -r   # a..b is lo..hi on side 1, hi..lo on side -1
                    if px==1: break
                    a,b=(a,w) if px==0 else (w,b)
            return 0
        s.lst={}
        for e,l in occ.items(): s.lst[e]=sorted(l,key=functools.cmp_to_key(lambda x,y:cmp(x,y,e)))
        s.dirty=False
    # ---------- route one net through free slots; it never crosses another net ----------
    def rip(s,n):
        q=s.seq[n]
        if q:
            for e in set(q): s.lst[e]=[x for x in s.lst[e] if x[0]!=n]
        s.seq[n]=None
    def regions(s,t):
        """slots of the 3 edges and the 3 corners of triangle t -> region ids"""
        a,b,c=t; pts=[];arcs=[] ; slotreg={};cornerreg={}
        # boundary walk a->b->c->a
        items=[]
        for u,v in((a,b),(b,c),(c,a)):
            items.append(('c',u)); e=ek(u,v); l=s.lst.get(e,[]); n=len(l); fw=(u<v)
            for k in range(n+1):
                kk=k if fw else n-k
                items.append(('s',e,kk))
                if k<n: items.append(('x',e,l[k] if fw else l[n-1-k]))
        ends={}
        for n,(S,T) in enumerate(s.nets):
            if s.seq[n] is None: continue
        # chord partner for each crossing point inside this triangle
        E3={ek(a,b),ek(b,c),ek(c,a)}
        pos={}
        for i,it in enumerate(items):
            if it[0]=='x': pos[it[2]]=i
            elif it[0]=='c': pos[('c',it[1])]=i
        partner={}
        for it in items:
            if it[0]!='x': continue
            n,i=it[2]; q=s.seq[n]; w=[x for x in t if x not in it[1]][0]
            for j in(i-1,i+1):
                if j<0 or j>=len(q):
                    vtx=s.nets[n][0] if j<0 else s.nets[n][1]
                    if vtx==w: partner[pos[(n,i)]]=pos[('c',w)]; partner.setdefault(('m',pos[('c',w)]),[]).append(pos[(n,i)])
                elif q[j] in E3 and q[j]!=it[1] and (n,j) in pos:
                    # the shared triangle of q[i],q[j] is this one
                    partner[pos[(n,i)]]=pos[(n,j)]
        # direct nets along an edge of this triangle: chord corner-corner lies on the edge itself
        par=list(range(len(items)))
        def f(x):
            while par[x]!=x: par[x]=par[par[x]]; x=par[x]
            return x
        L=len(items)
        cutc={int(k[1]) for k in partner if isinstance(k,tuple)}
        # neighbouring items join, unless a strand point (or a corner with a strand end) lies between
        for i in range(L):
            j=(i+1)%L
            if items[i][0]!='x' and items[j][0]!='x' and i not in cutc and j not in cutc: par[f(i)]=f(j)
        done=set()
        for p,q in list(partner.items()):
            if isinstance(p,tuple) or (q,p) in done or (p,q) in done: continue
            done.add((p,q))
            par[f((p-1)%L)]=f((q+1)%L); par[f((p+1)%L)]=f((q-1)%L)
        for i,it in enumerate(items):
            if it[0]=='s': slotreg[(it[1],it[2])]=f(i)
            elif it[0]=='c': cornerreg[it[1]]=f(i) if i not in cutc else None
        return slotreg,cornerreg
    def slotpos(s,e,k):
        n=len(s.lst.get(e,[])); t=(k+1)/(n+2); return s.P[e[0]]*(1-t)+s.P[e[1]]*t
    def route(s,n,pres,hard=False):
        S,T=s.nets[n]
        reg={}
        for t in s.tri: reg[t]=s.regions(t)
        e2t={}
        for t in s.tri:
            for u,v in((t[0],t[1]),(t[1],t[2]),(t[2],t[0])): e2t.setdefault(ek(u,v),[]).append(t)
        used={ek(*s.nets[m]) for m in range(len(s.nets)) if s.seq[m] is not None and len(s.seq[m])==0}
        byreg={}
        for t,(sr,cr) in reg.items():
            for (e,k),r in sr.items(): byreg.setdefault((t,r),[]).append((e,k))
        def price(e):
            if s.isb[e[0]] and s.isb[e[1]]: return None
            if e in used: return None     # a direct net lies on this edge
            m=len(s.lst.get(e,[])); d=s.dist(e); over=max(0.0,s.need(e,m+1)-d)
            if hard and over>0: return None
            if s.part is not None and s.part[e[0]]==s.part[e[1]]>=0: over*=8   # a gap inside one part cannot be widened
            return 0.3+(pres*over+s.hist.get(e,0.0)*(over>0))
        D={};prv={};h=[];ctr=0;best=(math.inf,None)
        P=s.P
        if ek(S,T) in s.edges() and not s.lst.get(ek(S,T)):
            s.seq[n]=[]; return math.dist(P[S],P[T])
        def relax(reg_key,frm,d0,p0):
            nonlocal ctr
            for nd in byreg[reg_key]:
                if frm is not None and nd==frm: continue
                e,k=nd
                if frm is None and S in e: continue
                pr=price(e)
                if pr is None: continue
                p=s.slotpos(e,k); d=d0+math.dist(p0,p)+pr
                if d<D.get(nd,math.inf)-1e-12: D[nd]=d; prv[nd]=(frm,reg_key); ctr+=1; heapq.heappush(h,(d,ctr,nd,reg_key[0]))
        for t in s.tri:
            if S in t:
                r=reg[t][1][S]
                if r is not None: relax((t,r),None,0.0,P[S])
        fin=None
        while h:
            d,_,nd,frt=heapq.heappop(h)
            if d>D[nd]: continue
            if d>=best[0]: break
            e,k=nd; p=s.slotpos(e,k)
            for t in e2t[e]:
                if t==frt: continue
                r=reg[t][0][(e,k)]
                if T in t and T not in e and reg[t][1][T]==r:
                    dd=d+math.dist(p,P[T])
                    if dd<best[0]: best=(dd,nd)
                relax((t,r),nd,d,p)
        if best[1] is None: return math.inf
        path=[];nd=best[1]
        while nd is not None: path.append(nd); nd=prv[nd][0]
        path.reverse()
        s.seq[n]=[e for e,k in path]
        ins={}
        for i,(e,k) in enumerate(path): ins.setdefault(e,[]).append((k,i))
        for e,l in ins.items():
            L=list(s.lst.get(e,[]))
            for k,i in sorted(l,reverse=True): L.insert(k,(n,i))
            s.lst[e]=L
        return best[0]
    def negotiate(s,iters=25,pres0=1.0,mul=1.5,seed=0,verbose=False):
        rng=np.random.default_rng(seed); M=len(s.nets)
        order=sorted(range(M),key=lambda n:math.dist(s.P[s.nets[n][0]],s.P[s.nets[n][1]]))
        pres=pres0; best=None
        for it in range(iters):
            c=s.counts(); bad={e for v,e,k in s.violations() if k>0}
            todo=[n for n in order if s.seq[n] is None or any(e in bad for e in s.seq[n])]
            if not todo: break
            for n in todo: s.rip(n); s.route(n,pres)
            v=[x for x in s.violations() if x[2]>0]; tot=sum(x[0] for x in v)
            un=sum(q is None for q in s.seq)
            if best is None or (un,tot)<best[0]: best=((un,tot),[None if q is None else list(q) for q in s.seq])
            for x,e,k in v: s.hist[e]=s.hist.get(e,0)+x
            pres*=mul; rng.shuffle(order)
            if verbose: print('  it',it,'todo',len(todo),'overfull gaps',len(v),'sum',round(tot,2),'unrouted',un,flush=True)
            if not v and not un: break
        if best and best[0]<((sum(q is None for q in s.seq)),sum(x[0] for x in s.violations() if x[2]>0)):
            s.seq=best[1]; s.rebuild()
        return best[0] if best else (0,0.0)

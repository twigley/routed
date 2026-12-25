"""B: local ranking, and relocation inside the routing loop."""
from flood import *
from scipy.stats import spearmanr
def final_check(W,parts,nets,pos,iters=60,seed=1):
    b=Board(W,parts,nets,pos,seed); best=10**9
    for t in range(iters):
        k,ov,bad=b.sweep()
        if bad==0: 
            wl=sum(len(p)-1 for p in b.paths); v=sum((np.abs(np.diff(p))==b.HW).sum() for p in b.paths); return 0,t+1,wl,v
        best=min(best,bad)
    # greedy: fewest nets to drop
    P=b.paths; drop=0; occ=b.occ.copy(); idx=[p for p in P if p is not None]; drop+=len(P)-len(idx)
    while True:
        c=[(occ[p]>1).sum() for p in idx]
        if max(c)==0: break
        j=int(np.argmax(c)); occ[idx[j]]-=1; idx.pop(j); drop+=1
    return drop,iters,0,0
def loop(W,parts,nets,pos,mode,rounds=12,per=5,seed=0):
    b=Board(W,parts,nets,pos,seed); moves=0
    for r in range(rounds):
        for _ in range(3): st=b.sweep()
        if st[2]==0: break
        b.pres=min(b.pres,20.0)
        heat=np.zeros(len(parts))
        for n,(x,y) in enumerate(nets):
            p=b.paths[n]; e=0 if p is None else (b.occ[p]>1).sum()+0.02*len(p); heat[x[0]]+=e; heat[y[0]]+=e
        for i in np.argsort(-heat)[:per]:
            i=int(i); ns=b.netsof(i)
            for n in ns: b.rip(n)
            C=b.costmap(i,mode); cur=C[b.pos[i]]; q=np.unravel_index(int(np.argmin(C)),C.shape)
            if C[q]<cur*0.995-1e-9 or not np.isfinite(cur):
                if np.isfinite(C[q]): b.pos[i]=(int(q[0]),int(q[1])); moves+=1; b.setown()
            for n in ns: b.route(n)
            # nets that now run under a pin of the moved part must be routed again
            for n in range(len(nets)):
                p=b.paths[n]
                if p is not None and any(b.own[c%b.HW] not in(-1,n) for c in p): b.rip(n); b.route(n)
    return b.pos,moves
if __name__=="__main__":
    a,bb=int(sys.argv[1]),int(sys.argv[2]);  M=int(sys.argv[4]); tot=[]
    for seed in range(a,bb):
        parts,nets=make(0,22,M,seed,loc=float(sys.argv[5])); area=sum(p[1][0]*p[1][1] for p in parts); W=round(math.sqrt(area/float(sys.argv[3]))); pos=sa(W,parts,nets,seed,steps=60000)
        t=time.time(); f0=final_check(W,parts,nets,pos); t0=time.time()-t
        t=time.time(); p1,m1=loop(W,parts,nets,pos,'manh'); t1=time.time()-t; f1=final_check(W,parts,nets,p1)
        t=time.time(); p2,m2=loop(W,parts,nets,pos,'flood'); t2=time.time()-t; f2=final_check(W,parts,nets,p2)
        tot.append((f0[0],f1[0],f2[0])); print(f"seed {seed} util {area/W/W:.2f} nets {len(nets)} | fixed {f0} {t0:.1f}s | relocate by length {f1} moves {m1} {t1:.1f}s | relocate by flood {f2} moves {m2} {t2:.1f}s",flush=True)
    T=np.array(tot); print('mean nets left',T.mean(0),'clean boards',(T==0).sum(0),'of',len(T))

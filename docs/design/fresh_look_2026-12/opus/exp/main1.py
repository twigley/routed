import sys
from pnr import *
from gen_test import instance
import copy
import pnr
def total(s): return float(sum(x[0] for x in s.violations()))+(float(sum(x[0] for x in s.viol2())) if pnr.CUT2 else 0.0)
def gap_loop(L,half,nets,xy,rot,B,rounds=12,steps=150,margin=0.12,verbose=False,seed=0,full=False,move=True):
    """alternate: negotiated routing on the sketch <-> gap program, on one live sketch. No grid and no track geometry."""
    s=sketch(L,xy,rot,nets,B); best=(1e9,xy,None); log=[]
    for r in range(rounds):
        if s.dirty: s.rebuild()
        s.negotiate(iters=6,pres0=1.0*1.3**r,seed=seed+r); v0=total(s); ov=0
        if move: xy,sc,ov=gap_program(s,L,half,xy,rot,B,steps=steps,margin=margin)
        if s.dirty: s.rebuild()
        v1=total(s)+5*max(0,ov-0.02); log.append((round(v0,1),round(v1,1)))
        if v1<best[0]-1e-6: best=(v1,xy.copy(),copy.deepcopy(s))
        if verbose: print('    round',r,log[-1],flush=True)
        if v1<1e-3: break
    if full: return best[1],best[0],log,best[2]
    return best[1],best[0],log
if __name__=="__main__":
    nic,nchip,M,B0,loc=12,8,int(sys.argv[4]),120,float(sys.argv[3])
    utils=[float(a) for a in sys.argv[2].split(',')]; tot={}
    for seed in range(int(sys.argv[1])):
        L,half,nets,(hxy,hrot,s)=instance(nic,nchip,seed,B0,M,loc); area=(4*half[:,0]*half[:,1]).sum()
        for u in utils:
            B=round(math.sqrt(area/u)); row=[]
            for wx in (0,8):
                t=time.time(); xy,rot,c=anneal(L,half,nets,B,mar=1.0,wx=wx,seed=seed,steps=600000); ta=time.time()-t
                f0=judge(pads(L,xy,rot),nets,B)[0]
                t=time.time(); xy2,sc,log=gap_loop(L,half,nets,xy,rot,B); tg=time.time()-t
                f1=judge(pads(L,xy2,rot),nets,B)[0]; ov=overlap(half,xy2,rot,B)
                mv=np.hypot(*(xy2-xy).T).mean(); row.append((f0,f1,round(sc,2)))
                k=(u,wx); tot.setdefault(k,[]).append((f0,f1,sc<0.5,ov))
                print(f"seed {seed} nets {len(nets)} pads {sum(map(len,L))} B {B} util {u} wx {wx}: judge fails before {f0} after {f1} | gap score {sc:.2f} overlap {ov:.2f} mean move {mv:.1f} | anneal {ta:.1f}s gap {tg:.1f}s {log}",flush=True)
    for k,v in tot.items():
        v=np.array(v,float); print(k,'mean fails before %.2f after %.2f | clean boards before %d after %d of %d'%(v[:,0].mean(),v[:,1].mean(),(v[:,0]==0).sum(),(v[:,1]==0).sum(),len(v)))

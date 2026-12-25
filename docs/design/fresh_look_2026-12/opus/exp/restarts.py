"""Is a negotiated router's result heavy-tailed in its random seed? Many short runs vs one long run, same total sweeps."""
from flood2 import *
import sys
rows=[]
for seed in (1,3,4,6,9,12):
    parts,nets=make(0,22,120,seed,loc=2.0); area=sum(p[1][0]*p[1][1] for p in parts)
    for u in(.52,.56):
        W=round(math.sqrt(area/u)); 
        try: pos=sa(W,parts,nets,seed,steps=60000)
        except AssertionError: continue
        sh=[final_check(W,parts,nets,pos,iters=30,seed=k)[0] for k in range(12)]
        lo=[final_check(W,parts,nets,pos,iters=360,seed=100+k)[0] for k in range(2)]
        rows.append((min(sh),np.median(sh),min(lo),np.mean(lo))); print(f'seed {seed} u {u} nets {len(nets)}: 12 runs x 30 sweeps {sorted(sh)} | 2 long runs x 360 sweeps {lo}',flush=True)
r=np.array(rows); print('best of 12 short %.2f, median short %.2f, mean long %.2f'%(r[:,0].mean(),r[:,1].mean(),r[:,3].mean()))

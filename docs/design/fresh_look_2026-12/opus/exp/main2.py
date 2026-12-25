import sys
from main1 import *; from realise import *
a,b=int(sys.argv[1]),int(sys.argv[2])
for seed in range(a,b):
    L,half,nets,_=instance(12,8,seed,120,60,25.); area=(4*half[:,0]*half[:,1]).sum()
    for u in(.35,.45,.55):
        B=round(math.sqrt(area/u)); xy,rot,c=anneal(L,half,nets,B,mar=1.0,wx=8,seed=seed,steps=600000)
        P=pads(L,xy,rot); t=time.time(); g0=judge(P,nets,B,tol=.1,iters=100)[0]; tg=time.time()-t
        t=time.time(); _,sc0,l0,s0=gap_loop(L,half,nets,xy,rot,B,full=True,move=False); t0=time.time()-t; r0=realise(s0,iters=500)
        t=time.time(); q,sc1,l1,s1=gap_loop(L,half,nets,xy,rot,B,full=True); t1=time.time()-t; r1=realise(s1,iters=500)
        g1=judge(pads(L,q,rot),nets,B,tol=.1,iters=100)[0]; mv=np.hypot(*(q-xy).T)
        print(f"R seed {seed} nets {len(nets)} util {u} B {B} | grid,fixed parts: {g0} ({tg:.1f}s) | sketch,fixed parts: score {sc0:.2f} exactfail {r0['fail']} ({t0:.1f}s) | sketch+moves: score {sc1:.2f} exactfail {r1['fail']} worst {r1['worst']:.2f} ({t1:.1f}s) ov {overlap(half,q,rot,B):.2f} move mean {mv.mean():.2f} max {mv.max():.2f} | grid at moved parts: {g1}",flush=True)

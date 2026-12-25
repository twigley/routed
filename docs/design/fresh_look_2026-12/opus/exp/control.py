"""Control: spread the parts without any knowledge of the routes (equal extra room between parts), then the same grid router, 500 sweeps."""
import sys
from main1 import *
for seed in range(15):
    L,half,nets,_=instance(12,8,seed,120,60,25.); area=(4*half[:,0]*half[:,1]).sum()
    for u in(.55,):
        B=round(math.sqrt(area/u)); xy,rot,c=anneal(L,half,nets,B,mar=1.0,wx=8,seed=seed,steps=600000); out=[]
        for cy in(1.5,):
            s=sketch(L,xy,rot,nets,B); q,sc,ov=gap_program(s,L,half,xy,rot,B,steps=120,cy=cy,margin=.12)
            out+=[judge(pads(L,q,rot),nets,B,tol=.1,iters=500)[0],overlap(half,q,rot,B),np.hypot(*(q-xy).T).mean()]
        print("C",seed,u,*[round(float(x),2) for x in out],flush=True)

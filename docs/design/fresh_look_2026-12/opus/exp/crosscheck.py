from main1 import *; from realise import *
# do the start polylines ever cross? (pure test of the topology bookkeeping)
tot=0
for seed in range(6):
    L,half,nets,_=instance(12,8,seed,120,60,25.); area=(4*half[:,0]*half[:,1]).sum()
    for u in(.35,.45):
        B=round(math.sqrt(area/u)); xy,rot,c=anneal(L,half,nets,B,mar=1.0,wx=0,seed=seed,steps=300000)
        q,sc,log,s=gap_loop(L,half,nets,xy,rot,B,full=True); r0=realise(s,iters=1); r=realise(s,iters=400)
        print(seed,u,'gap score',round(sc,2),'start crossings',r0['cross'],'| final crossings',r['cross'],'fails',r['fail'],'worst',round(r['worst'],3),'iters',r['iters'],flush=True)

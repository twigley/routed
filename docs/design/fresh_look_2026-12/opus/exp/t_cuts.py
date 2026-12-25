
from main1 import *
L,half,nets,_=instance(12,8,1,120,60,25.); area=(4*half[:,0]*half[:,1]).sum(); B=round(math.sqrt(area/.45)); xy,rot,c=anneal(L,half,nets,B,wx=8,seed=1,steps=200000)
s=sketch(L,xy,rot,nets,B); s.negotiate(iters=6); C=s.cuts2(); bad=0; full={x[2]:x[1] for x in C}; n=0
for (u,v) in list(s.edges()):
    a,b=s.opp.get((u,v)),s.opp.get((v,u))
    if a is None or b is None or s.isb[a] or s.isb[b]: continue
    if s.cross(a,b,v)<=1e-9 or s.cross(b,a,u)<=1e-9: continue
    q=copy.deepcopy(s); q.flip(u,v); k=q.counts().get(ek(a,b),0); m=full.get((u,v),0); n+=1; bad+=(k!=m)
print('second-ring cuts checked',n,'wrong',bad)

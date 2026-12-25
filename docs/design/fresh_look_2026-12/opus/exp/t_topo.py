import numpy as np,time
from topo import *
rng=np.random.default_rng(1)
B=30.; pts=[]
while len(pts)<40:
    p=rng.uniform(2,B-2,2)
    if all(np.hypot(*(p-q))>2.6 for q in pts): pts.append(p)
bd=[(x,y) for x in np.arange(0,B+.1,5) for y in(0,B)]+[(x,y) for y in np.arange(5,B-.1,5) for x in(0,B)]
P=np.array(pts+bd); R=np.r_[np.full(40,.75),np.zeros(len(bd))]; isb=np.r_[np.zeros(40),np.ones(len(bd))]
idx=rng.permutation(40); nets=[(int(idx[2*i]),int(idx[2*i+1])) for i in range(20)]
s=Sketch(P,R,isb,nets); s.box=(0,0,B,B)
t=time.time(); print(s.negotiate(verbose=True,iters=12),time.time()-t)
# consistency: rebuild gives the same order as insertion
a={e:list(l) for e,l in s.lst.items() if l}; s.rebuild(); b={e:l for e,l in s.lst.items() if l}
print('order same after rebuild:',a==b, len(a), sum(a[e]!=b.get(e) for e in a))
# random motion keeps the class: move, flip, move back, flip back
q0=[list(q) for q in s.seq]; P0=s.P.copy(); f=0
for k in range(200):
    d=np.zeros_like(P0); d[:40]=rng.normal(0,.05,(40,2)); s.P+=d; assert s.valid(),k; f+=s.lawson()
P1=s.P.copy()
for k in range(1,201): s.P=P1+(P0-P1)*k/200; assert s.valid(); f+=s.lawson()
print('flips',f,'same sequences after return trip:',q0==s.seq)

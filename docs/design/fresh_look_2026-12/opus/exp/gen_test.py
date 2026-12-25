import sys
from pnr import *
def instance(nic,nchip,seed,B0,M,loc=6.0):
    """hidden solvable board: random spread placement, nets accepted only if the sketch router can add them without any overfull gap"""
    L,half=make(nic,nchip,seed); r=np.random.default_rng(seed+1000)
    xy,rot,c=anneal(L,half,[(0,1)],B0,mar=3.0,steps=100000,seed=seed)
    P=pads(L,xy,rot); part=np.repeat(np.arange(len(L)),[len(l) for l in L]); free=set(range(len(P))); nets=[]
    s=sketch(L,xy,rot,[],B0); s.lst={}
    tries=0
    while len(nets)<M and tries<4000 and len(free)>1:
        tries+=1; a=int(r.choice(sorted(free))); cand=[b for b in free if part[b]!=part[a]]
        if not cand: continue
        d=np.hypot(*(P[cand]-P[a]).T); w=np.exp(-d/loc); b=int(r.choice(cand,p=w/w.sum()))
        s.nets.append((a,b)); s.seq.append(None)
        if s.route(len(s.nets)-1,0.0,hard=True)==math.inf: s.nets.pop(); s.seq.pop(); continue
        free-={a,b}; nets.append((a,b))
    return L,half,nets,(xy,rot,s)
if __name__=="__main__":
    for seed in range(3):
        L,half,nets,(xy,rot,s)=instance(6,8,seed,60,24)
        area=(4*half[:,0]*half[:,1]).sum()
        t=time.time(); f=judge(pads(L,xy,rot),nets,60); print('hidden board: nets',len(nets),'pads',sum(map(len,L)),'part area',round(area),'judge fails',f[0],'iters',f[1],round(time.time()-t,1),'s',flush=True)
        for B in (44,38,34):
            for wx in (0,8):
                xy1,rot1,c=anneal(L,half,nets,B,mar=1.0,wx=wx,seed=seed); t=time.time(); f=judge(pads(L,xy1,rot1),nets,B); t=time.time()-t
                print('  B',B,'util',round(area/B/B,2),'wx',wx,'overlap',round(overlap(half,xy1,rot1,B),2),'judge fails',f[0],'iters',f[1],round(t,1),'s',flush=True)

"""Self-contained toy routing experiment. CPython, one thread. No dependencies."""
import random, sys, csv, time
from heapq import heappop, heappush
from itertools import pairwise

W,H,N = 14,11,7
S = W*H
def point(x,y,z=0):
    return x+W*y+S*z

def case(seed,shift):
    rng=random.Random(seed)
    rows=list(range(N))
    rng.shuffle(rows)
    ends=[(point(0,i+2),point(W-1,j+2+shift)) for i,j in enumerate(rows)]
    pads={v for pair in ends for v in pair}
    blocks=set()
    for _ in range(10):
        x,y,z=rng.randrange(2,W-3),rng.randrange(H-1),rng.randrange(2)
        for a in (x,x+1):
            for b in (y,y+1):
                blocks.add(point(a,b,z))
    adj=[[] for _ in range(2*S)]
    for v in range(2*S):
        z,p=divmod(v,S)
        y,x=divmod(p,W)
        if v in blocks: continue
        for a,b in [(x+1,y),(x-1,y),(x,y+1),(x,y-1)]:
            u=point(a,b,z)
            if 0<=a<W and 0<=b<H and u not in blocks:
                adj[v].append((u,1))
        u=point(x,y,1-z)
        if 0<x<W-1 and x not in (6,7) and u not in blocks:
            adj[v].append((u,4))
    return ends,pads,adj

def path(src,dst,pads,adj,price):
    dist=[10**9]*(2*S)
    prev=[None]*(2*S)
    dist[src]=0
    q=[(0,src)]
    while q:
        d,v=heappop(q)
        if d!=dist[v]: continue
        if v==dst:
            res=[]
            while v is not None:
                res.append(v)
                v=prev[v]
            return tuple(reversed(res))
        for u,w in adj[v]:
            a=d+w+price[u]
            if a<dist[u] and (u not in pads or u==dst):
                dist[u]=a
                prev[u]=v
                heappush(q,(a,u))
    return ()

def pack(pools):
    # Exhaustive feasibility over stored paths only. Fewest choices first.
    def dfs(left,used):
        if not left: return []
        choices,i=min((([m for m in pools[i] if not used&m],i) for i in left),
                      key=lambda pair:len(pair[0]))
        for m in choices:
            res=dfs(left-{i},used|m)
            if res is not None: return [(i,pools[i][m])]+res
        return None
    return dfs(set(range(N)),0)

def verify(paths,ends,pads,adj):
    assert sorted(i for i,p in paths)==list(range(N))
    seen=set()
    for i,p in paths:
        assert (p[0],p[-1])==ends[i] and not pads.intersection(p[1:-1])
        assert not seen.intersection(p) and len(p)==len(set(p))
        seen.update(p)
        for a,b in pairwise(p):
            assert any(u==b for u,w in adj[a])

def run(seed,shift,rounds,trial):
    ends,pads,adj=case(seed,shift)
    hp=sum(W-1+abs(a//W-b//W) for a,b in ends)
    rng=random.Random(seed+98765+trial*100000)
    paths=[()]*N
    count=[0]*(2*S)
    hist=[0]*(2*S)
    pools=[{} for _ in ends]
    first=0
    route=0
    early=pools
    start=time.perf_counter_ns()
    for t in range(1,rounds+1):
        order=list(range(N))
        rng.shuffle(order)
        for i in order:
            for v in paths[i]: count[v]-=1
            price=[a+(2+t)*b for a,b in zip(hist,count)]
            p=path(*ends[i],pads,adj,price)
            if not p: break
            paths[i]=p
            for v in p: count[v]+=1
            pools[i][sum(1<<v for v in p)]=p
        if not p: break
        if max(count)<=1 and not first:
            first=t
            verify(list(enumerate(paths)),ends,pads,adj)
        for v,c in enumerate(count): hist[v]+=2*max(0,c-1)
        if t==rounds//3:  
            route=time.perf_counter_ns()-start
            early=[dict(d) for d in pools]
    end=time.perf_counter_ns()
    res=pack(early)
    stop=time.perf_counter_ns()
    full=pack(pools)
    if full: verify(full,ends,pads,adj)
    assert full or (not first and not res)
    if res: verify(res,ends,pads,adj)
    assert not (0<first<=rounds//3) or res
    return [seed,shift,hp,trial,first,int(bool(res)),int(bool(full)),sum(map(len,early)),route,end-start,stop-end]

if __name__=='__main__':
    base,num,k=map(int,sys.argv[1:])
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow('seed shift hp trial first pool full candidates prefix_ns total_ns pack_ns'.split())
    for seed in range(base,base+num):
        def score(shift):
            return sum(abs(a//W-b//W) for a,b in case(seed,shift)[0])
        shifts=sorted((0,-2,2),key=score)
        for shift in shifts:
            out.writerow(run(seed,shift,3*k,0))
        for trial in (1,2):
            out.writerow(run(seed,shifts[0],3*k,trial))

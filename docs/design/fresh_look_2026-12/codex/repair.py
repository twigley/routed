"""One additional pass versus trying to complete six compatible paths."""
from study import case,path,pack,verify,N,S,W
import csv,random,sys,time

def search(seed):
    def score(shift):
        return sum(abs(a//W-b//W) for a,b in case(seed,shift)[0])
    shift=min((0,-2,2),key=score)
    ends,pads,adj=case(seed,shift)
    rng=random.Random(seed+98765)
    paths=[()]*N
    count=[0]*(2*S)
    hist=[0]*(2*S)
    pools=[{} for _ in ends]
    for t in range(1,8):
        if t==7:
            early=[dict(d) for d in pools]
            last=[{sum(1<<v for v in p):p} for p in paths]
            start=time.perf_counter_ns()
        order=list(range(N))
        rng.shuffle(order)
        for i in order:
            for v in paths[i]: count[v]-=1
            price=[a+(2+t)*b for a,b in zip(hist,count)]
            p=path(*ends[i],pads,adj,price)
            if not p: return [seed,shift,0,0,0,0,0,0,0,0,0]
            paths[i]=p
            for v in p: count[v]+=1
            pools[i][sum(1<<v for v in p)]=p
        for v,c in enumerate(count): hist[v]+=2*max(0,c-1)
    baseline=pack(pools)
    elapsed=time.perf_counter_ns()-start
    if baseline: verify(baseline,ends,pads,adj)
    if pack(early):
        assert baseline
        return [seed,shift,1,1,1,1,0,0,0,0,0]
    def repair(source):
        tic=time.perf_counter_ns()
        calls=0
        for i in range(N):
            d=source.copy()
            d[i]={0:()}
            partial=pack(d)
            if partial is None: continue
            occupied={v for _,p in partial for v in p}
            calls+=1
            p=path(*ends[i],pads|occupied,adj,[0]*(2*S))
            if p:
                verify([(j,q) for j,q in partial if j!=i]+[(i,p)],ends,pads,adj)
                return 1,calls,time.perf_counter_ns()-tic
        return 0,calls,time.perf_counter_ns()-tic
    simple,a,b=repair(last)
    rich,c,d=repair(early)
    return [seed,shift,0,int(bool(baseline)),simple,rich,a,c,elapsed,b,d]

if __name__=='__main__':
    writer=csv.writer(sys.stdout,lineterminator='\n')
    writer.writerow('seed shift pool6 pool7 last6 all6 last_calls all_calls pass_ns last_ns all_ns'.split())
    for i in range(2000,2600): writer.writerow(search(i))

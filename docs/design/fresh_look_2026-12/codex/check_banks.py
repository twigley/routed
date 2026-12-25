"""Independent segment-distance check, arc consistency, and exhaustive validation."""
import csv,random
from functools import lru_cache
from itertools import combinations,product

# Each primitive is layer, radius, xlow, xhigh, ylow, yhigh.
@lru_cache(None)
def geometry(a,b,r,z,k):
    path=[(0,30,0,0,a,a),(0,30,8,8,b,b),
          (0,r,0,1,a,a),(0,r,7,8,b,b),
          (z,r,1,k,a,a),(z,r,k,k,min(a,b),max(a,b)),(z,r,k,7,b,b)]
    if z:
        for layer in (0,1):
            path.extend([(layer,55,1,1,a,a),(layer,55,7,7,b,b)])
    return tuple(path)

def legal(p,q):
    for l,r,a,b,c,d in p:
        for layer,s,e,f,g,h in q:
            if l!=layer: continue
            dx=max(0,a-f,e-b)
            dy=max(0,c-h,g-d)
            if 10000*(dx*dx+dy*dy)<(22+r+s)**2: return False
    return True

@lru_cache(None)
def compat(p,q): return legal(p,q)

def exact(domains):
    if not domains: return True
    return any(exact([[q for q in row if compat(p,q)] for row in domains[1:]]) for p in domains[0])

def supports(domains):
    while all(domains):
        narrowed=[[p for p in row if all(i==j or any(compat(p,q) for q in others)
                       for j,others in enumerate(domains))] for i,row in enumerate(domains)]
        if narrowed==domains: break
        domains=narrowed
    return int(all(domains))

def check(seed,flip,dy,hp,order,access,solved):
    rng=random.Random(seed)
    perm=list(range(5))
    rng.shuffle(perm)
    wide=rng.randrange(5)
    ko=[]
    for _ in range(7):
        x,y,l=rng.randrange(2,7),rng.randrange(11),rng.randrange(2)
        ko.append((l,30,x,x,y,y))
    rows=[2,3,5,7,8]
    ends=[rows[4-i if flip else i]+dy for i in perm]
    domains=[]
    for i,(a,b) in enumerate(zip(rows,ends)):
        opts=[geometry(a,b,41 if i==wide else 20,z,k) for z,k in product((0,1), range(2,7))]
        domains.append([p for p in opts if legal(p,ko)])
    assert all(domains)==access
    assert exact(domains)==solved
    full=supports(domains)
    assert not solved or full
    thin=supports([[p for p in row if p[5][2] in (2,4,6)] for row in domains])
    return thin,full

with open('banks.csv') as f:
    data=[list(map(int,row.values())) for row in csv.DictReader(f)]
assert len(data)==5000
thin=[]
for d in data:
    small,big=check(*d)
    thin.append(small)
    d.append(big)
print("thin survivors",sum(thin),"solved poses lost",sum(d[6] and not t for t,d in zip(thin,data)))
print("solved boards lost",sum(any(d[6] for d in data[i:i+10]) and not any(t and d[6] for t,d in zip(thin[i:i+10],data[i:i+10])) for i in range(0,len(data),10)))
for order in (0,1):
    groups=[sorted([d for d in data[i:i+10] if d[-1] and d[4]>=order],key=lambda d:d[3])
              for i in range(0,len(data),10)]
    print('order required',order,'poses',sum(map(len,groups)), 'boards',sum(bool(g) for g in groups),
          'solved top 1,2,all', [sum(any(d[-2] for d in g[:k]) for g in groups) for k in (1,2,10)])
print([d for d in data if d[0]==3070])


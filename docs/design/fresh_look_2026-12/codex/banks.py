"""Exhaust a restricted two-bank, two-layer family. All lengths in hundredths of pitch."""
import random,itertools,csv,sys
from functools import lru_cache

# Board rectangle [-1,9] x [-1,11]. Top pad radius 30, clearance 22.
Y=(2,3,5,7,8)
poses=list(itertools.product((False,True),(0,-1,1,-2,2)))
def mask(x,y,z):
    return 1<<((z*11+y)*9+x)

@lru_cache(None)
def shape(a,b,z,k,r):
    # Radius keyed masks for wire and via. Top runs from (0,a) to (8,b)
    # or changes layer at both edges of the inner rectangle.
    pts=[(0,a,0),(1,a,0),(7,b,0),(8,b,0)]
    pts.extend((x,a,z) for x in range(1,k+1))
    pts.extend((k,y,z) for y in range(min(a,b),max(a,b)+1))
    pts.extend((x,b,z) for x in range(k,8))
    copper={r:set(pts)}
    if z: copper[55]={(x,y,l) for x,y in ((1,a),(7,b)) for l in (0,1)}
    return encode(copper)

def encode(copper):
    ban={r:0 for r in (20,41,55)}
    # Every radius sum + gap < sqrt(2) pitches. Only equal and axial neighbours matter.
    for radius,pts in copper.items():
        u=v=0
        for x,y,z in pts:
            u|=mask(x,y,z)
            for i,j in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if 0<=i<=8 and 0<=j<=10: v|=mask(i,j,z)
        for r in ban:
            ban[r]|=u
            if r+radius+22>100: ban[r]|=v
    return tuple(sum(mask(*p) for p in copper.get(r,())) for r in (20,41,55)),tuple(ban.values())
def ok(p,ban):
    return not any(x&y for x,y in zip(p[0],ban))

def solve(options,ban):
    if not options: return []
    lists=[[p for p in row if ok(p,ban)] for row in options]
    i=min(range(len(lists)),key=lambda i:len(lists[i]))
    for p in lists.pop(i):
        q=solve(lists,tuple(a|b for a,b in zip(p[1],ban)))
        if q is not None: return q+[p]
    return None

def run(seed):
    rng=random.Random(seed)
    perm=list(range(5))
    rng.shuffle(perm)
    wide=rng.randrange(5)
    ko={(rng.randrange(2,7),rng.randrange(11),rng.randrange(2)) for _ in range(7)}
    ban=encode({30:ko})[1]
    for flip,dy in poses:
        dest=[(10-Y[j] if flip else Y[j])+dy for j in perm]
        hp=sum(8+abs(a-b) for a,b in zip(Y,dest))
        order=not any(x>y>z for x,y,z in itertools.combinations(dest,3))
        options=[list(dict.fromkeys(shape(a,b,z,k,41 if i==wide else 20)
                          for z in (0,1) for k in range(2,7)))
                 for i,(a,b) in enumerate(zip(Y,dest))]
        access=all(any(ok(p,ban) for p in row) for row in options)
        result=solve(options,ban)
        if result:
            assert access and order and len(result)==5
            assert all(ok(p,q[1]) and ok(q,p[1]) for p,q in itertools.combinations(result,2))
        yield [seed,int(flip),dy,hp,int(order),int(access),int(bool(result))]

if __name__=='__main__':
    writer=csv.writer(sys.stdout,lineterminator='\n')
    writer.writerow('seed flip dy hp order access solved'.split())
    for i in range(3000,3500): writer.writerows(run(i))

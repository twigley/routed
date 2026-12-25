import csv,statistics
with open('study.csv') as f:
    rows=[{k:int(v) for k,v in d.items()} for d in csv.DictReader(f)]
groups=[rows[i:i+5] for i in range(0,len(rows),5)]
assert all(len(g)==5 and g[0]['hp']==min(d['hp'] for d in g) for g in groups)
def hits(d):
    return [0<d['first']<=6,d['pool'],d['first']>0,d['full']]
def combine(g):
    return [int(any(a)) for a in zip(*map(hits,g))]
def counts(t): return list(map(sum,zip(*t)))
def diff(a,b): return [sum(x and not y for x,y in zip(a,b)),sum(y and not x for x,y in zip(a,b))]
center=[g[0] for g in groups]
print('6, pool6, 18, pool18')
for label,r in [('center',center),('poses',[d for g in groups for d in g[:3]])]:
    x=list(zip(*map(hits,r)))
    print(label,counts(map(hits,r)), 'pool6 v 18',diff(x[1],x[2]))
    for k in ['candidates','prefix_ns','pack_ns','total_ns']:
        a=sorted(d[k] for d in r)
        print(k,statistics.median(a),a[int(.95*len(a))],max(a),sum(a))
m=[combine(g[:3]) for g in groups]
r=[combine(g[::3]+[g[4]]) for g in groups]
print('move',counts(m),'restart',counts(r))
for a,b in zip(zip(*m),zip(*r)):print('move vs restart',diff(a,b))
print('pool6 move v pool18 center',diff([d[1] for d in m],[d['full'] for d in center]))
print('move gains all higher hp',counts([[a and not b for a,b in zip(combine(g[:3]),combine([d for d in g[:3] if d['hp']==g[0]['hp']]))] for g in groups]))
for filt in [lambda g:g[0]['pool'] and not g[0]['first'],lambda g: not g[0]['full'] and any(d['pool'] and d['hp']>g[0]['hp'] for d in g[1:3])]:
    print('example',next((g for g in groups if filt(g)),None))
import csv,statistics
with open('repair.csv') as f:
    rows=[{k:int(v) for k,v in d.items()} for d in csv.DictReader(f)]
print(len(rows))
fails=[d for d in rows if not d['pool6']]
for k in rows[0]:
    vals=[d[k] for d in fails]
    print(k,sum(d[k] for d in rows),sum(vals),statistics.median(vals),max(vals))
for x,y in [('all6','pool7'),('last6','pool7'),('all6','last6')]:
    print(x,y, sum(d[x]>d[y] for d in fails),sum(d[y]>d[x] for d in fails))
print('no six',sum(d['all_calls']==0 for d in fails))
print('zero timing',sum(d['pass_ns']==0 for d in fails))

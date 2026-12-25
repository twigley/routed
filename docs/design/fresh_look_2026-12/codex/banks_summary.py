import csv
with open('banks.csv') as f:
    rows=[{k:int(v) for k,v in d.items()} for d in csv.DictReader(f)]
gs=[rows[i:i+10] for i in range(0,len(rows),10)]
def choose(g,fields):
    return sorted([d for d in g if all(d[k] for k in fields)],key=lambda d:d['hp'])
for fields in ([],['order'],['access'],['order','access']):
    options=[choose(g,fields) for g in gs]
    print(fields,sum(map(len,options)),sum(bool(g) for g in options),
          [sum(any(d['solved'] for d in g[:n]) for g in options) for n in (1,2,3,10)],
          sum(any(d['solved'] and d['hp']==g[0]['hp'] for d in g) for g in options))
print('solved poses',sum(d['solved'] for d in rows))
print('strict gap at both',next(g for g in gs if any(d['solved'] for d in g) and min(d['hp'] for d in g if d['solved'])>choose(g,['order','access'])[0]['hp']))

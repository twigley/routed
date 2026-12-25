import re,glob,sys,numpy as np
PAT=sys.argv[1]
R=[]
for f in sorted(glob.glob(PAT)):
    for l in open(f):
        m=re.match(r'R seed (\d+) nets (\d+) util ([\d.]+) B \d+ \| grid,fixed parts: (\d+) \(([\d.]+)s\) \| sketch,fixed parts: score ([\d.]+) exactfail (\d+) \(([\d.]+)s\) \| sketch\+moves: score ([\d.]+) exactfail (\d+) worst ([\d.]+) \(([\d.]+)s\) ov ([\d.]+) move mean ([\d.]+) max ([\d.]+) \| grid at moved parts: (\d+)',l)
        if m: R.append([float(x) for x in m.groups()])
R=np.array(R); print('boards',len(R))
for u in (.35,.45,.55,None):
    r=R if u is None else R[R[:,2]==u]; n=len(r)
    if n==0: continue
    print('util',u,'n',n,'| clean boards: grid fixed',(r[:,3]==0).sum(),'sketch fixed',(r[:,6]==0).sum(),'sketch+moves',(r[:,9]==0).sum(),'grid at moved',(r[:,15]==0).sum(),'| nets left: %.2f %.2f %.2f %.2f'%(r[:,3].mean(),r[:,6].mean(),r[:,9].mean(),r[:,15].mean()),'| move mean %.2f max %.2f'%(r[:,13].mean(),r[:,14].max()),'| time median grid %.1f sketch+moves %.1f'%(np.median(r[:,4]),np.median(r[:,11])))
z=np.r_[R[:,[5,6]],R[:,[8,9]]]; a=z[:,0]<.005
print('gap test says yes:',a.sum(),'of which exact check clean',(z[a,1]==0).sum(),'| says no:',(~a).sum(),'of which exact clean',(z[~a,1]==0).sum())
either=((R[:,3]==0)|(R[:,9]==0)).sum(); print('either method clean',either)

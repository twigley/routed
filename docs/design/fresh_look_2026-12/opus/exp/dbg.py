from main1 import *; from realise import *
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
def draw(s,r,fn,B,half=None,xy=None,rot=None,title=''):
    f,ax=plt.subplots(figsize=(7,7)); 
    if half is not None:
        for h,p,ro in zip(half,xy,rot):
            a,b=(h if ro%2==0 else h[::-1]); ax.add_patch(plt.Rectangle(p-[a,b],2*a,2*b,fc='#eee',ec='#999'))
    for p in s.P[~s.isb]: ax.add_patch(plt.Circle(p,RP,fc='#c60'))
    X=r['X']; cm=plt.get_cmap('tab20'); lw=0.5*7*72*.77/B
    for (a,b),n in zip(r['seg'],r['sn']): ax.plot(X[[a,b],0],X[[a,b],1],'-',color=cm(n%20),lw=lw,solid_capstyle='round')
    ax.set_xlim(0,B);ax.set_ylim(0,B);ax.set_aspect('equal');ax.set_title(title);f.savefig(fn,dpi=90);plt.close(f)
if __name__=="__main__":
    for seed,u,wx in((2,.25,8),(2,.35,0),(0,.35,0)):
        L,half,nets,_=instance(12,8,seed,120,60,25.); area=(4*half[:,0]*half[:,1]).sum(); B=round(math.sqrt(area/u))
        xy,rot,c=anneal(L,half,nets,B,mar=1.0,wx=wx,seed=seed,steps=600000)
        for name in('before','after'):
            if name=='before': q=xy; _,ov,log,s=gap_loop(L,half,nets,xy,rot,B,full=True,move=False)
            else:
                q,sc,log,s=gap_loop(L,half,nets,xy,rot,B,full=True); ov=sc
            t=time.time(); r=realise(s); t=time.time()-t
            j=[judge(pads(L,q,rot),nets,B,tol=tl)[0] for tl in(0,.1)]
            print(seed,u,wx,name,log[-1],len(log),'gap overfull',round(float(ov),2),'realise: nets failing',r['fail'],'worst',round(r['worst'],3),'cross',r['cross'],'iters',r['iters'],round(t,1),'s | grid judge',j,flush=True)
            draw(s,r,f'fig_{seed}_{u}_{wx}_{name}.png',B,half,q,rot,f'{name}: exact-check fails {r["fail"]}')

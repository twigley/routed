"""All nets at once: one factorisation of the grid Laplacian, one back-solve per net. Does the summed flow predict where the router really fights?"""
from flood2 import *
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu
from scipy.stats import spearmanr
from scipy.ndimage import uniform_filter
res=[]
for seed in (1,2,3,4,6,12):
    parts,nets=make(0,22,120,seed,loc=2.0); area=sum(p[1][0]*p[1][1] for p in parts); W=round(math.sqrt(area/.5)); pos=sa(W,parts,nets,seed,steps=60000)
    b=Board(W,parts,nets,pos)
    # soft pins: low conductance instead of a hole, so that one matrix serves every net
    g=np.ones(W*W); g[b.own!=-1]=0.05
    t=time.time(); I=np.arange(W*W).reshape(W,W); e=np.r_[np.c_[I[:,:-1].ravel(),I[:,1:].ravel()],np.c_[I[:-1].ravel(),I[1:].ravel()]]; c=2/(1/g[e[:,0]]+1/g[e[:,1]])
    n=W*W; A=coo_matrix((np.r_[-c,-c,c,c],(np.r_[e[:,0],e[:,1],e[:,0],e[:,1]],np.r_[e[:,1],e[:,0],e[:,0],e[:,1]])),shape=(n,n)).tocsc()+coo_matrix((np.full(n,1e-6),(range(n),range(n))),shape=(n,n)).tocsc()
    lu=splu(A); rhs=np.zeros((n,len(nets)))
    for k,(a,q) in enumerate(nets): rhs[b.cell(a),k]=1; rhs[b.cell(q),k]=-1
    X=lu.solve(rhs); te=time.time()-t
    def dens(X,p=1):
        f=np.abs(X[e[:,0]]-X[e[:,1]])*c[:,None]; f=f**p; d=np.zeros(n); s=f.sum(1); np.add.at(d,e[:,0],s/2); np.add.at(d,e[:,1],s/2); return d
    el=dens(X)
    # bounding-box estimate (RUDY)
    ru=np.zeros((W,W))
    for a,q in nets:
        y1,x1=divmod(b.cell(a),W); y2,x2=divmod(b.cell(q),W); h,w=abs(y1-y2)+1,abs(x1-x2)+1; ru[min(y1,y2):max(y1,y2)+1,min(x1,x2):max(x1,x2)+1]+=(h+w-1)/(h*w)
    t=time.time()
    for _ in range(25): st=b.sweep()
    tr=time.time()-t; hist=(b.hist[:n]+b.hist[n:]).reshape(W,W); use=(b.occ[:n]+b.occ[n:]).reshape(W,W).astype(float); F=lambda z:uniform_filter(z.reshape(W,W).astype(float),5).ravel()
    m=np.zeros((W,W),bool); m[3:-3,3:-3]=True; m=m.ravel()
    r=[spearmanr(F(p)[m],F(q)[m])[0] for q in(hist,use) for p in(el,ru)]; res.append(r)
    print(f'seed {seed} W {W} nets {len(nets)} | all-net solve {te*1e3:.0f} ms, 25 sweeps {tr*1e3:.0f} ms | rank corr with fought-over cells: electric {r[0]:.2f} box {r[1]:.2f} | with final use: electric {r[2]:.2f} box {r[3]:.2f}',flush=True)
print('mean',np.mean(res,0).round(2))

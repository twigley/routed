from via import *
L,half,nets=netlist(6,6,24,0); area=(4*half[:,0]*half[:,1]).sum(); B=round(math.sqrt(area/.35)); xy,rot,c=anneal(L,half,nets,B,mar=.8,wx=2,seed=0,steps=200000)
b=Bd(L,half,np.zeros(len(L),int),xy,rot,nets,B); t=time.time(); r=b.solve(verbose=True); print(len(nets),'nets',B,r[0],r[2],time.time()-t); print(exact(r[1]))

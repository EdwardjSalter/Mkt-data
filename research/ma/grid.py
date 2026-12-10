import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import numpy as np, pandas as pd
from bt import *
res=[]
for root in ['ES','NQ']:
    d=load(root); bh=run(d,pd.Series(1,index=d.index))
    b1,b2=halves(bh[0],bh[1])
    for f in [3,5,8,10,13]:
        for s in [8,13,21,34,50]:
            if s<=f: continue
            up=d.P.ewm(span=f,adjust=False).mean()>d.P.ewm(span=s,adjust=False).mean()
            r,pos,_=run(d,up.astype(int)); a=stats(r,pos); h1,h2=halves(r,pos)
            res.append(dict(idx=root,fast=f,slow=s,Sh=a['Sharpe'],dSh1=h1['Sharpe']-b1['Sharpe'],dSh2=h2['Sharpe']-b2['Sharpe'],DD=a['MaxDD'],Tr=a['Trades']))
g=pd.DataFrame(res); g.to_csv('grid.csv'); print(g.round(2).to_string())
print(g.assign(both=(g.dSh1>0)&(g.dSh2>0)).groupby('idx').both.mean())

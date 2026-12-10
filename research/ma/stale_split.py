import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import pandas as pd, numpy as np
from bt import load
rows=[]
for root,nm in [('ES','S&P'),('NQ','Nasdaq')]:
    d=load(root); O=d.P.shift(1)*(1+d.r_on); f=d.P.shift(-20)/O.shift(-1)-1; h1=d.index<'2022-01-01'
    tr=d['up_50/200 SMA']
    for k in ['8/21 EMA','20/50 SMA']:
        sb=(d['up_'+k]==-1)&(d['age_'+k]>=5)
        for tl,tm in [('all',tr!=0),('50>200',tr==1),('50<200',tr==-1)]:
            for lab,m in [('stale below',sb&tm),('all days',tm)]:
                ep=((m)&~(m.shift(fill_value=False))).sum()
                rows.append(dict(idx=nm,pair=k,trend=tl,cond=lab,days=int(m.sum()),episodes=int(ep),avg20=f[m].mean()*100,
                    H1=f[m&h1].mean()*100,H2=f[m&~h1].mean()*100,dH1=int((m&h1).sum()),dH2=int((m&~h1).sum()),up=(f[m]>0).mean()*100))
t=pd.DataFrame(rows); t.to_csv('stale_split.csv',index=False); print(t.round(2).to_string())

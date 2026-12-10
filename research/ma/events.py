import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import numpy as np, pandas as pd
from bt import *
pd.set_option('display.width',250)
out={}
for root in ['ES','NQ']:
    d=load(root)
    O=d.P.shift(1)*(1+d.r_on)   # chained open
    fwd={h:(d.P.shift(-h)/O.shift(-1)-1) for h in [5,10,20]}   # enter next open, exit close t+h
    h1=d.index<'2022-01-01'
    # 4 fresh vs stale
    rows=[]
    for k in PAIRS:
        for st,lab in [(1,'ABOVE'),(-1,'BELOW')]:
            for ag,al in [((0,4),'fresh 0-4d'),((5,9999),'stale 5d+')]:
                m=(d['up_'+k]==st)&d['age_'+k].between(*ag)
                r=dict(pair=k,state=lab,age=al,n_days=int(m.sum()),n_cross=int((m&(d['age_'+k]==0)).sum()))
                for h,f in fwd.items():
                    r[f'{h}d avg']=f[m].mean(); r[f'{h}d up%']=(f[m]>0).mean()
                    r[f'{h}d avg H1']=f[m&h1].mean(); r[f'{h}d avg H2']=f[m&~h1].mean()
                rows.append(r)
    base={f'{h}d':(f.mean(),(f>0).mean(),f[h1].mean(),f[~h1].mean()) for h,f in fwd.items()}
    t4=pd.DataFrame(rows); t4.to_csv(f'idea4_{root}.csv')
    print(root,'BASE',{k:tuple(round(x,4) for x in v) for k,v in base.items()})
    print(t4[['pair','state','age','n_cross','5d avg','10d avg','20d avg','20d up%','20d avg H1','20d avg H2']].round(4).to_string())
    # 5 golden/death crosses (50/200) and 20/50 too
    ev=[]
    for k in ['50/200 SMA','20/50 SMA']:
        x=d['up_'+k]; c=x[(x!=x.shift())&x.shift().notna()].iloc[1:] if False else x[(x!=x.shift())].iloc[1:]
        for t,v in c.items():
            i=d.index.get_loc(t); e=O.iloc[i+1] if i+1<len(d) else np.nan
            r=dict(pair=k,date=t.date(),type='golden' if v>0 else 'death')
            for h in [20,60,120,250]:
                r[f'{h}d']=d.P.iloc[i+h]/e-1 if i+h<len(d) else np.nan
            ev.append(r)
    t5=pd.DataFrame(ev); t5.to_csv(f'idea5_{root}.csv')
    print(t5[t5.pair=='50/200 SMA'].round(3).to_string())
    print(t5.groupby(['pair','type'])[['20d','60d','120d','250d']].agg(['mean','count']).round(3))
    bh={h:(d.P.shift(-h)/O.shift(-1)-1).mean() for h in [20,60,120,250]}; print('uncond',{k:round(v,3) for k,v in bh.items()})
    # 7 big days
    big=(d.r_cc.abs()>=0.02); bigs=(d.r_s.abs()>=0.02)
    nxt5=lambda b: b.shift(-1).rolling(5).max().shift(-4)   # any big day in t+1..t+5
    rows=[]
    rows.append(dict(cond='All days (base)',n=len(d),cc=nxt5(big).mean(),sess=nxt5(bigs).mean()))
    for k in PAIRS:
        m=d['age_'+k]==0
        rows.append(dict(cond=f'Day of {k} cross',n=int(m.sum()),cc=nxt5(big)[m].mean(),sess=nxt5(bigs)[m].mean()))
    for st,lab in [(1,'50>200 (uptrend)'),(-1,'50<200 (downtrend)')]:
        m=d['up_50/200 SMA']==st
        rows.append(dict(cond=f'In {lab}',n=int(m.sum()),cc=nxt5(big)[m].mean(),sess=nxt5(bigs)[m].mean()))
    t7=pd.DataFrame(rows); t7.to_csv(f'idea7a_{root}.csv'); print(t7.round(3))
    # big day next day, by trend state
    rows=[]
    for st,lab in [(0,'All'),(1,'50>200'),(-1,'50<200')]:
        m=(d['up_50/200 SMA']==st) if st else pd.Series(True,index=d.index)
        for h,lh in [(h1,'2016-21'),(~h1,'2022-26'),(pd.Series(True,index=d.index).values,'All')]:
            mm=m&h
            rows.append(dict(trend=lab,period=lh,base=big.shift(-1)[mm].mean(),after_big=big.shift(-1)[mm&big].mean(),n_big=int((mm&big).sum())))
    t7b=pd.DataFrame(rows); t7b.to_csv(f'idea7b_{root}.csv'); print(t7b.round(3))

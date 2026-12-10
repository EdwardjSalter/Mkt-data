import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import numpy as np, pandas as pd
from bt import load, run, stats, halves
exec(open('/home/user/repo/research/ma/dip_bt.py').read().split('res=[]')[0].split('from bt import')[0])
from dip_bt import sig_for
rows=[]
for root,nm in [('ES','S&P'),('NQ','Nasdaq')]:
    d=load(root)
    S={'Buy & hold':pd.Series(1,index=d.index),
       '8/21 EMA long/flat':(d['up_8/21 EMA']>0).astype(int),
       '50/200 SMA long/flat':(d['up_50/200 SMA']>0).astype(int),
       'All aligned long/flat':((d['up_8/21 EMA']+d['up_20/50 SMA']+d['up_50/200 SMA'])==3).astype(int),
       '20/50 dip, exit on cross':sig_for(d,'20/50 SMA','cross')}
    for k,s in S.items():
        r,pos,_=run(d,s); h=halves(r,pos)
        for lab,x in zip(['2016-21','2022-26'],h):
            rows.append(dict(idx=nm,strat=k,half=lab,CAGR=round(x['CAGR']*100,1),Sharpe=round(x['Sharpe'],2),MaxDD=round(x['MaxDD']*100,1),InMkt=round(x['InMkt']*100)))
t=pd.DataFrame(rows); t.to_csv('halves_table.csv',index=False)
print(t.pivot_table(index=['idx','strat'],columns='half',values=['CAGR','Sharpe','MaxDD','InMkt']).round(2).to_string())

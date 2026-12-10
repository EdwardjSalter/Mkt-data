import pandas as pd, numpy as np
IDX={'ES':'S&P 500','NQ':'Nasdaq 100'}
rows=[]
for k in ['ES','NQ']:
    d=pd.read_csv(f'results_{k}.csv')
    b=d[d.name=='Buy & hold'].iloc[0]
    for _,r in d.iterrows():
        nm=r['name']; idea=nm.split(' ')[0] if nm[0].isdigit() else 'B&H'
        rows.append({'id':f"{k}: {nm}",'index':IDX[k],'idea':idea,'strategy':nm[2:] if nm[0].isdigit() else nm,
          'cagr':round(r.CAGR*100,1),'sharpe':round(r.Sharpe,2),'maxdd':round(r.MaxDD*100,1),'trades':int(r.Trades),
          'hit':round(r.Hit*100),'inmkt':round(r.InMkt*100),'sharpe_1621':round(r.Sh_1,2),'sharpe_2226':round(r.Sh_2,2),
          'beats_bh_both_halves':'yes' if (r.Sh_1>b.Sh_1 and r.Sh_2>b.Sh_2 and nm!='Buy & hold') else 'no',
          'overnight_pct':round(r.OnPct*100),'session_pct':round(r.SessPct*100)})
s=pd.DataFrame(rows); s.to_csv('out/summary.csv',index=False)
# equity weekly
L=[]
keep={'Buy & hold':'Buy & hold','1 8/21 EMA long/flat':'8/21 EMA long/flat','1 3/8 EMA long/flat':'3/8 EMA long/flat','1 50/200 SMA long/flat':'50/200 SMA long/flat'}
for k in ['ES','NQ']:
    e=pd.read_csv(f'equity_{k}.csv',index_col=0,parse_dates=True)[list(keep)].rename(columns=keep)
    e=e.resample('W-FRI').last()
    for c in e: 
        for t,v in e[c].items(): L.append(dict(index=IDX[k],date=t.strftime('%Y-%m-%d'),strategy=c,growth=round(v,4)))
pd.DataFrame(L).to_csv('out/equity.csv',index=False)
# grid
g=pd.read_csv('grid.csv',index_col=0); g['index']=g.idx.map(IDX); g['pair']=g.fast.astype(str)+'/'+g.slow.astype(str)
g['id']=g['index']+' '+g.pair; g['sharpe']=g.Sh.round(2); g['vs_bh_1621']=g.dSh1.round(2); g['vs_bh_2226']=g.dSh2.round(2); g['maxdd']=(g.DD*100).round(1)
g['beats_both']=np.where((g.dSh1>0)&(g.dSh2>0),'yes','no')
g[['id','index','pair','fast','slow','sharpe','vs_bh_1621','vs_bh_2226','beats_both','maxdd']].to_csv('out/grid.csv',index=False)
# idea4
L=[]
for k in ['ES','NQ']:
    t=pd.read_csv(f'idea4_{k}.csv',index_col=0)
    for _,r in t.iterrows():
        L.append(dict(id=f"{IDX[k]} {r.pair} {r.state} {r.age}",index=IDX[k],pair=r.pair,state=r.state,age=r.age.split(' ')[0],
          fwd20_pct=round(r['20d avg']*100,2),fwd20_1621=round(r['20d avg H1']*100,2),fwd20_2226=round(r['20d avg H2']*100,2),fwd10_pct=round(r['10d avg']*100,2),up20_pct=round(r['20d up%']*100)))
b4=pd.DataFrame(L)
# base
import sys; sys.path.insert(0,'.')
from bt import load
B=[]
for k in ['ES','NQ']:
    d=load(k); O=d.P.shift(1)*(1+d.r_on); f=d.P.shift(-20)/O.shift(-1)-1; h=d.index<'2022-01-01'
    B.append(dict(id=f"{IDX[k]} all days",index=IDX[k],pair='all',state='ALL',age='all',fwd20_pct=round(f.mean()*100,2),fwd20_1621=round(f[h].mean()*100,2),fwd20_2226=round(f[~h].mean()*100,2),fwd10_pct=round((d.P.shift(-10)/O.shift(-1)-1).mean()*100,2),up20_pct=round((f>0).mean()*100)))
pd.concat([pd.DataFrame(B),b4]).to_csv('out/fresh_stale.csv',index=False)
# idea5
L=[]
for k in ['ES','NQ']:
    t=pd.read_csv(f'idea5_{k}.csv',index_col=0); t=t[t.pair=='50/200 SMA']
    for _,r in t.iterrows():
        L.append({'id':f"{IDX[k]} {r.date}",'index':IDX[k],'date':r.date,'type':r.type,**{f'fwd{h}d_pct':(round(r[f'{h}d']*100,1) if pd.notna(r[f'{h}d']) else None) for h in [20,60,120,250]}})
pd.DataFrame(L).to_csv('out/golden_death.csv',index=False)
# idea7
L=[]
for k in ['ES','NQ']:
    t=pd.read_csv(f'idea7a_{k}.csv',index_col=0)
    for _,r in t.iterrows(): L.append(dict(id=f"{IDX[k]} {r.cond}",index=IDX[k],condition=r.cond,days=int(r.n),big_cc_next5_pct=round(r.cc*100,1),big_session_next5_pct=round(r.sess*100,1)))
pd.DataFrame(L).to_csv('out/bigdays_after.csv',index=False)
L=[]
for k in ['ES','NQ']:
    t=pd.read_csv(f'idea7b_{k}.csv',index_col=0)
    for _,r in t.iterrows(): L.append(dict(id=f"{IDX[k]} {r.trend} {r.period}",index=IDX[k],trend=r.trend,period=r.period,next_day_big_base_pct=round(r.base*100,1),next_day_big_after_big_pct=round(r.after_big*100,1),big_days=int(r.n_big)))
pd.DataFrame(L).to_csv('out/bigdays_trend.csv',index=False)

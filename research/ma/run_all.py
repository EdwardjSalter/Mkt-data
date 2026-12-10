import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import numpy as np, pandas as pd, json
from bt import *
OUT={}
def row(d,name,sig,exe='open'):
    r,pos,part=run(d,sig,exe); s=stats(r,pos); h1,h2=halves(r,pos)
    s.update(CAGR_1=h1['CAGR'],Sh_1=h1['Sharpe'],CAGR_2=h2['CAGR'],Sh_2=h2['Sharpe'],
             OnPct=part.on.sum(),SessPct=part.sess.sum(),DD_1=h1['MaxDD'],DD_2=h2['MaxDD']); s['name']=name; return s,r
for root in ['ES','NQ']:
    d=load(root); res=[]; eqs={}
    def add(name,sig,exe='open'):
        s,r=row(d,name,sig,exe); res.append(s); eqs[name]=(1+r).cumprod()
    add('Buy & hold',pd.Series(1,index=d.index))
    # 1 plain
    for k in PAIRS:
        up=d['up_'+k]
        add(f'1 {k} long/flat',(up>0).astype(int)); add(f'1 {k} long/short',up)
        add(f'1 {k} long/flat (close fill)',(up>0).astype(int),'close')
    # 2 trend filter
    tr=d['up_50/200 SMA']
    for k in ['3/8 EMA','8/21 EMA','20/50 SMA']:
        up=d['up_'+k]
        add(f'2 {k} + 50>200 filter long/flat',((up>0)&(tr>0)).astype(int))
        add(f'2 {k} + 50/200 filter long/short',np.where((up>0)&(tr>0),1,np.where((up<0)&(tr<0),-1,0)))
    # 3 all aligned
    for nm,ks in [('8/21,20/50,50/200',['8/21 EMA','20/50 SMA','50/200 SMA']),('all four incl 3/8',list(PAIRS))]:
        S=sum(d['up_'+k] for k in ks); n=len(ks)
        add(f'3 All aligned {nm} long/flat',(S==n).astype(int))
        add(f'3 All aligned {nm} long/short',np.where(S==n,1,np.where(S==-n,-1,0)))
    # 6 pullback: 50>200, day's low touches SMA20 (or 50) while prior close above it; buy next open; exit on close<SMA50 or after N days
    for ma in ['sma20','sma50']:
        for hold in [5,10,20]:
            touch=(d.l<=d[ma])&(d.P.shift()/1>0)&(d.c.shift()>0)
            # compare on chained price: low ratio
            lowP=d.P*d.l/d.c; ent=(lowP<=d[ma])&(d.P.shift()>d[ma].shift())&(d.sma50>d.sma200)
            pos=pd.Series(0,index=d.index); left=0
            for i,t in enumerate(d.index):
                if left>0: pos.iloc[i]=1; left-=1
                if ent.iloc[i] and left==0: pos.iloc[i]=1; left=hold-1
            add(f'6 Pullback to {ma.upper()} in uptrend, hold {hold}d',pos)
    df=pd.DataFrame(res).set_index('name'); OUT[root]=df
    df.to_csv(f'/home/user/repo/research/ma/results_{root}.csv')
    pd.DataFrame(eqs).to_csv(f'/home/user/repo/research/ma/equity_{root}.csv')
pd.set_option('display.width',250); pd.set_option('display.max_rows',200)
for k,v in OUT.items():
    print(k); print(v[['CAGR','Sharpe','MaxDD','Trades','Hit','InMkt','CAGR_1','Sh_1','CAGR_2','Sh_2','OnPct','SessPct']].round(3).to_string())

"""Buy the dip in an uptrend: fast MA below slow MA for 5+ days while 50>200 SMA -> buy next US open.
Exits compared: hold N days, exit when fast crosses back above slow, stop-loss from entry (with 20d max hold)."""
import sys; sys.path.insert(0,'/home/user/repo/research/ma')
import numpy as np, pandas as pd
from bt import load, run, stats, halves
IDX={'ES':'S&P 500','NQ':'Nasdaq 100'}
def sig_for(d,k,exit_rule,n=20,stop=None):
    st=d['up_'+k].values; age=d['age_'+k].values; tr=d['up_50/200 SMA'].values
    P=d.P.values; O=(d.P.shift(1)*(1+d.r_on)).values
    s=np.zeros(len(d)); i=0; L=len(d)
    while i<L:
        if st[i]==-1 and age[i]==5 and tr[i]==1 and i+1<L:
            ent=O[i+1]; j=i
            while j<L:
                s[j]=1; held=j-i+1
                if exit_rule=='hold' and held>=n: break
                if exit_rule=='cross' and st[j]==1: s[j]=0; break
                if exit_rule=='stop' and (j>i and P[j]/ent-1<=-stop or held>=n):
                    if P[j]/ent-1<=-stop: s[j]=0
                    break
                j+=1
            i=j+1; continue
        i+=1
    return pd.Series(s,index=d.index)
res=[]; trades=[]
for root in ['ES','NQ']:
    d=load(root); one=pd.Series(1,index=d.index)
    r,pos,_=run(d,one); a=stats(r,pos); h1,h2=halves(r,pos)
    res.append(dict(index=IDX[root],strategy='Buy & hold',pair='',exit='',CAGR=a['CAGR'],Sharpe=a['Sharpe'],MaxDD=a['MaxDD'],Trades=1,Hit=np.nan,InMkt=1,AvgTrade=np.nan,Avg_1=np.nan,Avg_2=np.nan,Sh_1=h1['Sharpe'],Sh_2=h2['Sharpe'],Tr_1=np.nan,Tr_2=np.nan))
    for k in ['20/50 SMA','8/21 EMA']:
        for ex,lab,kw in [('hold','Hold 5 days',dict(n=5)),('hold','Hold 10 days',dict(n=10)),('hold','Hold 20 days',dict(n=20)),
                          ('cross','Until fast MA crosses back above',{}),('stop','Hold 20 days, 3% stop',dict(n=20,stop=0.03)),('stop','Hold 20 days, 5% stop',dict(n=20,stop=0.05))]:
            s=sig_for(d,k,ex,**kw); r,pos,_=run(d,s); a=stats(r,pos); h1,h2=halves(r,pos)
            g=(pos!=pos.shift()).cumsum(); T=[(grp.index[0],(1+(r[grp.index]-d.rf[grp.index])).prod()-1) for kk,grp in pos[pos!=0].groupby(g[pos!=0])]
            tt=pd.DataFrame(T,columns=['start','ret']); f=tt.start<'2022-01-01'
            for _,x in tt.iterrows(): trades.append(dict(index=IDX[root],pair=k,exit=lab,start=x.start.date(),ret=x.ret))
            res.append(dict(index=IDX[root],strategy=f'{k} dip, {lab}',pair=k,exit=lab,CAGR=a['CAGR'],Sharpe=a['Sharpe'],MaxDD=a['MaxDD'],Trades=a['Trades'],Hit=a['Hit'],InMkt=a['InMkt'],
                AvgTrade=tt.ret.mean(),Avg_1=tt.ret[f].mean(),Avg_2=tt.ret[~f].mean(),Sh_1=h1['Sharpe'],Sh_2=h2['Sharpe'],Tr_1=int(f.sum()),Tr_2=int((~f).sum())))
    # baseline: avg excess return of holding N days from a random uptrend open
    O=d.P.shift(1)*(1+d.r_on); h=d.index<'2022-01-01'; up=d['up_50/200 SMA']==1
    for n in [5,10,20]:
        fw=d.P.shift(-n)/O.shift(-1)-1
        print(root,n,'baseline uptrend avg',round(fw[up].mean()*100,2),'H1',round(fw[up&h].mean()*100,2),'H2',round(fw[up&~h].mean()*100,2))
t=pd.DataFrame(res); t.to_csv('dip_results.csv',index=False); pd.DataFrame(trades).to_csv('dip_trades.csv',index=False)
pd.set_option('display.width',250)
x=t.copy()
for c in ['CAGR','MaxDD','Hit','InMkt','AvgTrade','Avg_1','Avg_2']: x[c]=x[c]*100
print(x.drop(columns=['pair','exit']).round(2).to_string())

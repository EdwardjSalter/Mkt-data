"""MA crossover backtests on daily ES/NQ (cash-session prices, roll-free chained index).
Signal from close t. Default execution: next US open (t+1 09:30 NY). Overnight and session returns kept separate."""
import numpy as np, pandas as pd
COST=0.0002          # per side per unit of position change (2bp: SPY/QQQ spread + slippage)
PAIRS={'3/8 EMA':(3,8,'e'),'8/21 EMA':(8,21,'e'),'20/50 SMA':(20,50,'s'),'50/200 SMA':(50,200,'s')}
def load(root):
    d=pd.read_csv(f'/home/user/repo/research/ma/{root}_daily.csv',index_col=0,parse_dates=True)
    d['r_on']=d.o/d.pc-1; d['r_s']=d.c/d.o-1; d['r_cc']=d.c/d.pc-1
    d=d.iloc[1:].copy(); d['P']=(1+d.r_cc).cumprod()
    for k,(f,s,t) in PAIRS.items():
        m=(lambda n: d.P.ewm(span=n,adjust=False).mean()) if t=='e' else (lambda n: d.P.rolling(n).mean())
        d['f_'+k]=m(f); d['s_'+k]=m(s); d['up_'+k]=(d['f_'+k]>d['s_'+k]).astype(int)*2-1
        st=d['up_'+k]; d['age_'+k]=st.groupby((st!=st.shift()).cumsum()).cumcount()
    d['sma20']=d.P.rolling(20).mean(); d['sma50']=d.P.rolling(50).mean(); d['sma200']=d.P.rolling(200).mean()
    # cash: fed funds target midpoint from research/dates/fed_changes.txt (0.375% at start of 2016)
    ch=[l.split() for l in open('/home/user/repo/research/dates/fed_changes.txt') if l[0].isdigit()]
    rate=pd.Series(0.375,index=d.index)
    for dt,bp in ch: rate[rate.index>=dt]+=int(bp)/100
    d['rf']=rate/100/252
    return d.loc[d.sma200.first_valid_index():].copy()
def run(d,sig,exe='open'):
    s=pd.Series(sig,index=d.index).fillna(0)
    if exe=='open':
        ps=s.shift(1).fillna(0); po=s.shift(2).fillna(0)
        r=(1+po*d.r_on)*(1+ps*d.r_s)-1 - (ps-po).abs()*COST
        part=pd.DataFrame({'on':po*d.r_on,'sess':ps*d.r_s})
        pos=ps
    else:   # at the close of signal day (MOC)
        p=s.shift(1).fillna(0); r=p*d.r_cc-(s-p).abs().shift(1).fillna(0)*COST
        part=pd.DataFrame({'on':p*d.r_on,'sess':p*d.r_s}); pos=p
    r=r+d.rf   # futures = excess return; add cash so lines read like SPY/QQQ total return with idle cash in T-bills
    r.attrs['rf']=d.rf
    return r,pos,part
def stats(r,pos):
    eq=(1+r).cumprod(); yrs=len(r)/252
    cagr=eq.iloc[-1]**(1/yrs)-1; x=r-r.attrs.get('rf',0); sh=x.mean()/x.std()*np.sqrt(252) if x.std()>0 else np.nan
    dd=(eq/eq.cummax()-1).min()
    g=(pos!=pos.shift()).cumsum(); tr=[(1+r[g==k]).prod()-1 for k in g[pos!=0].unique()]
    return dict(CAGR=cagr,Sharpe=sh,MaxDD=dd,Trades=len(tr),Hit=np.mean(np.array(tr)>0) if tr else np.nan,
                InMkt=(pos!=0).mean(),Long=(pos>0).mean())
def halves(r,pos):
    a=r.index<'2022-01-01'; rf=r.attrs['rf']
    r1,r2=r[a].copy(),r[~a].copy(); r1.attrs['rf']=rf[a]; r2.attrs['rf']=rf[~a]
    return stats(r1,pos[a]),stats(r2,pos[~a])

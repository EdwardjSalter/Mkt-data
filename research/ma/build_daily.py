"""Daily OHLC-at-cash-session from ES/NQ 1-min: prev close, open(09:30 NY), close(16:00 NY), same front contract."""
import sys; sys.path.insert(0, '/home/user/repo/research/scripts')
import pandas as pd
from data import load_futures, days, session_close
D='/home/user/repo/research/data'
for root in ['ES','NQ']:
    ser=load_futures(root,D); rows=[]; prev=None
    for d,op,cl,s in days(ser):
        o=s.loc[op:op+pd.Timedelta(minutes=4)]
        t,c=session_close(s,cl)
        if not len(o) or c is None: prev=None; continue
        # previous close from same contract
        pc=None
        if prev is not None:
            x=s.loc[prev-pd.Timedelta(minutes=10):prev-pd.Timedelta(minutes=1)]
            pc=x['c'].iloc[-1] if len(x) else None
        sess=s.loc[op:cl-pd.Timedelta(minutes=1)]
        rows.append(dict(date=d,pc=pc,o=o['o'].iloc[0],h=sess['h'].max(),l=sess['l'].min(),c=c))
        prev=cl
    df=pd.DataFrame(rows).set_index('date'); df.to_csv(f'/home/user/repo/research/ma/{root}_daily.csv'); print(root,len(df),df.index[0],df.index[-1],df.pc.isna().sum())

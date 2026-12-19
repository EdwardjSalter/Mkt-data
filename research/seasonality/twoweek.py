"""Two-week seasonality: split each calendar year into 26 blocks of 14 days (block 26 takes Dec 24-31),
compound daily returns inside each block per year, then compare blocks.
Returns: cc = close-to-close (prev cash close -> close), sess = 09:30-16:00 NY only, on = overnight.
Significance: circular-shift permutation within each year (keeps volatility clustering, breaks calendar link).
Family-wise p uses the max deviation across all 26 blocks, so it accounts for testing 26 blocks at once."""
import numpy as np, pandas as pd, datetime as dt
from scipy.stats import binomtest
rng = np.random.default_rng(1)
DIR = '/home/user/mkt-data/research/ma'; OUT = '/home/user/mkt-data/research/seasonality'
LAST = pd.Timestamp('2026-12-07')
def label(b):
    s = dt.date(2025,1,1)+dt.timedelta(days=14*b); e = dt.date(2025,12,31) if b==25 else s+dt.timedelta(days=13)
    return f"{s:%d %b}-{e:%d %b}"
def block_of(doy): return np.minimum((doy-1)//14, 25)

def year_matrix(r):
    """years x 26 matrix of compounded log return; NaN where block not fully in data."""
    df = r.to_frame('r'); df['y']=df.index.year; df['b']=block_of(df.index.dayofyear)
    m = df.groupby(['y','b']).r.sum().unstack()
    for y in m.index:   # drop incomplete blocks in last year
        for b in m.columns:
            end = pd.Timestamp(y,1,1)+pd.Timedelta(days=(365 if b==25 else 14*b+13))
            if end > LAST: m.loc[y,b]=np.nan
    return m

def perm(r, nperm=5000):
    """null distribution of block means via random circular shift of each year's trading days"""
    df = r.to_frame('r'); df['y']=df.index.year; df['b']=block_of(df.index.dayofyear)
    groups=[(g.r.values, g.b.values, y) for y,g in df.groupby('y')]
    obs = year_matrix(r); valid = ~obs.isna().values
    out = np.empty((nperm,26))
    for k in range(nperm):
        rows=[]
        for v,b,y in groups:
            vs=np.roll(v, rng.integers(len(v))); rows.append(np.bincount(b,weights=vs,minlength=26))
        M=np.array(rows); M=np.where(valid,M,np.nan); out[k]=np.nanmean(M,0)
    return out

res=[]
for root in ['ES','NQ']:
    d = pd.read_csv(f'{DIR}/{root}_daily.csv', index_col=0, parse_dates=True).dropna(subset=['pc'])
    series = {'cc':np.log(d.c/d.pc), 'sess':np.log(d.c/d.o), 'on':np.log(d.o/d.pc)}
    for kind, r in series.items():
        m = year_matrix(r); M=np.expm1(m)*100
        null = perm(r, 3000 if kind=='cc' else 1000)
        mu = m.values[~np.isnan(m.values)].mean(); dev_null = np.abs(null-null.mean(0)).max(1)
        allpos = (M.values[~np.isnan(M.values)]>0).mean()
        for b in range(26):
            x=M[b].dropna(); lx=m[b].dropna()
            p_one = (np.abs(null[:,b]-null[:,b].mean()) >= abs(lx.mean()-null[:,b].mean())).mean()
            p_fam = (dev_null >= abs(lx.mean()-null[:,b].mean())).mean()
            h1=x[x.index<=2021]; h2=x[x.index>=2022]
            res.append(dict(index=root, kind=kind, block=b+1, dates=label(b), n=len(x),
                mean=x.mean(), median=x.median(), hit=(x>0).mean()*100, best=x.max(), worst=x.min(),
                p_block=p_one, p_family=p_fam,
                p_hit=binomtest(int((x>0).sum()),len(x),allpos).pvalue,
                mean_16_21=h1.mean(), mean_22_26=h2.mean(), hit_16_21=(h1>0).mean()*100, hit_22_26=(h2>0).mean()*100,
                avg_all_blocks=np.expm1(mu)*100, hit_all_blocks=allpos*100))
        if kind=='cc': M.round(2).to_csv(f'{OUT}/{root}_blocks_by_year.csv')
R=pd.DataFrame(res); R.round(3).to_csv(f'{OUT}/twoweek_results.csv', index=False)
pd.set_option('display.width',250); pd.set_option('display.max_rows',200)
for root in ['ES','NQ']:
    print(R[(R['index']==root)&(R.kind=='cc')].drop(columns=['index','kind']).round(2).to_string(index=False))

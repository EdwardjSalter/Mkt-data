"""Load minute bars and build a per-day view that never mixes two futures contracts.

Futures (Databento ES/NQ): bars carry instrument_id. For each US trading day the front contract is the
one with the most volume in that day's cash session; that day's previous close, overnight and session
are all read from that same contract, so a roll never shows up as a move.
CFD (Dukascopy .npz): a single series, used as is.
"""
import glob
import numpy as np, pandas as pd, pandas_market_calendars as mcal

def load_futures(root, data_dir):
    files = sorted(glob.glob(f"{data_dir}/{root}_m1_*.parquet"))
    df = pd.concat(pd.read_parquet(f) for f in files)
    df.index = pd.to_datetime(df.index, utc=True)
    df = df.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c", "volume": "v"})
    return {iid: g.drop(columns="instrument_id").sort_index().loc[lambda x: ~x.index.duplicated()]
            for iid, g in df.groupby("instrument_id")}

def load_cfd(path):
    z = np.load(path)
    df = pd.DataFrame({k: z[k] / 1000.0 for k in "ohlc"}, index=pd.to_datetime(z["t"], unit="s", utc=True))
    df["v"] = 1.0
    return {0: df[~df.index.duplicated()].sort_index()}

def days(series):
    """Yield (date, open_ts, close_ts, bars_of_front_contract) for each full NYSE session."""
    first = min(s.index[0] for s in series.values()); last = max(s.index[-1] for s in series.values())
    sched = mcal.get_calendar("NYSE").schedule(first.date().isoformat(), last.date().isoformat())
    for d, (op, cl) in sched[["market_open", "market_close"]].iterrows():
        best, bv = None, 0
        for iid, s in series.items():
            v = s.loc[op:cl - pd.Timedelta(minutes=1), "v"].sum()
            if v > bv: best, bv = iid, v
        if best is not None:
            yield d, op, cl, series[best]

def session_close(s, cl):
    """Close price at the US cash close (last bar starting before it, within 10 minutes)."""
    x = s.loc[cl - pd.Timedelta(minutes=10):cl - pd.Timedelta(minutes=1)]
    return (x.index[-1], x["c"].iloc[-1]) if len(x) else (None, None)

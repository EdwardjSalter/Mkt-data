"""Trading-signal tests: is a big day (|close-to-close| >= 2%) more likely after certain set-ups?

Input: the daily table produced from the minute data (US cash session, New York close to close).
For each condition we report how many days met it (n), the share followed by a big day, a big
sell-off and a big rally, versus the base rate across all days.
"""
import sys
import numpy as np, pandas as pd

def daily(path):
    from big_days import load
    import pandas_market_calendars as mcal
    df = load(path)
    s = mcal.get_calendar("NYSE").schedule(df.index[0].date().isoformat(), df.index[-1].date().isoformat())
    out = []
    for d, (op, cl) in s[["market_open", "market_close"]].iterrows():
        sess = df.loc[op:cl - pd.Timedelta(minutes=1)]
        if len(sess) < 30 or (cl - sess.index[-1]) > pd.Timedelta(minutes=10) or (sess.index[0] - op) > pd.Timedelta(minutes=10):
            continue
        out.append({"date": d.date(), "open": sess["o"].iloc[0], "high": sess["h"].max(), "low": sess["l"].min(),
                    "close": sess["c"].iloc[-1]})
    return pd.DataFrame(out).set_index("date")

def table(d, thresh=0.02):
    d = d.copy()
    d["ret"] = d.close.pct_change()
    d["gap"] = d.open / d.close.shift() - 1
    d["intraday"] = d.close / d.open - 1
    d["range"] = d.high / d.low - 1
    d["big"] = d.ret.abs() >= thresh
    d["bigdn"] = d.ret <= -thresh
    d["bigup"] = d.ret >= thresh
    d["vol20"] = d.ret.rolling(20).std() * np.sqrt(252)
    d["wd"] = pd.to_datetime(d.index).dayofweek
    nxt = lambda c: c.shift(-1)
    d["nbig"], d["nbigdn"], d["nbigup"] = nxt(d.big), nxt(d.bigdn), nxt(d.bigup)
    return d.iloc[1:-1].dropna(subset=["ret"])

def conditions(d):
    pos = (d.close - d.low) / (d.high - d.low)
    rng_rank = d["range"].rolling(20).apply(lambda x: (x[-1] <= x).mean() if len(x) else np.nan, raw=True)  # share of last 20 days with range >= today's
    up, dn = d.ret > 0, d.ret < 0
    streak = d.ret.apply(np.sign).groupby((d.ret.apply(np.sign) != d.ret.apply(np.sign).shift()).cumsum()).cumcount() + 1
    q = d.vol20.rank(pct=True)
    third_fri = (d.wd == 4) & pd.Series([15 <= x.day <= 21 for x in pd.to_datetime(d.index)], index=d.index)
    prev_big_fri_mon = (d.wd == 4) & d.big  # Friday big -> next day (normally Monday)
    C = {
        "All days (base rate)": pd.Series(True, index=d.index),
        "After a big day (either way)": d.big,
        "After a big sell-off": d.bigdn,
        "After a big rally": d.bigup,
        "After 2 big days in a row": d.big & d.big.shift(1, fill_value=False),
        "After a 1-2% day either way": d.ret.abs().between(0.01, 0.02, inclusive="left"),
        "After a quiet day (under 0.5%)": d.ret.abs() < 0.005,
        "After a reversal down (new high above prior day, closes below prior close)": (d.high > d.high.shift()) & (d.ret < 0),
        "After a reversal up (new low below prior day, closes above prior close)": (d.low < d.low.shift()) & (d.ret > 0),
        "After an outside day that reverses (takes out both prior high and low)": (d.high > d.high.shift()) & (d.low < d.low.shift()),
        "After a big intraday turn: gap 1%+ one way, closes against it": (d.gap.abs() >= 0.01) & (np.sign(d.ret) != np.sign(d.gap)),
        "After closing in the bottom 10% of the day's range": pos <= 0.1,
        "After closing in the top 10% of the day's range": pos >= 0.9,
        "After an inside day (high and low inside the prior day's)": (d.high < d.high.shift()) & (d.low > d.low.shift()),
        "After the narrowest range of the last 20 days": rng_rank == 1.0 / 20,
        "After 3+ down days in a row": dn & (streak >= 3),
        "After 3+ up days in a row": up & (streak >= 3),
        "After 5+ up days in a row": up & (streak >= 5),
        "When 20-day volatility is in its top fifth": q >= 0.8,
        "When 20-day volatility is in its bottom fifth": q <= 0.2,
        "Monday after a big Friday": prev_big_fri_mon,
        "Day after options-expiry Friday": third_fri,
    }
    return C

def run(d):
    rows = []
    for name, m in conditions(d).items():
        m = m.fillna(False).astype(bool)
        x = d[m]
        rows.append({"Condition (the day before)": name, "Cases": len(x),
                     "Next day big %": 100 * x.nbig.mean(), "Big sell-off %": 100 * x.nbigdn.mean(), "Big rally %": 100 * x.nbigup.mean()})
    return pd.DataFrame(rows)

def same_day(d):
    """Signals you can see before or at the US open, for the same day's close-to-close move."""
    rows = []
    for lab, m in {"All days": pd.Series(True, index=d.index),
                   "Opens 1%+ lower": d.gap <= -0.01, "Opens 1%+ higher": d.gap >= 0.01,
                   "Opens 0.5 to 1% lower": d.gap.between(-0.01, -0.005, inclusive="right"),
                   "Opens 0.5 to 1% higher": d.gap.between(0.005, 0.01, inclusive="left"),
                   "Opens within 0.5%": d.gap.abs() < 0.005}.items():
        x = d[m]
        rows.append({"At the 2:30 open (UK)": lab, "Cases": len(x), "Big day %": 100 * x.big.mean(),
                     "Big sell-off %": 100 * x.bigdn.mean(), "Big rally %": 100 * x.bigup.mean()})
    return pd.DataFrame(rows)

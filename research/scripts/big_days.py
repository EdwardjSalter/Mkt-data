"""Big S&P 500 / Nasdaq 100 days: when the move started (UK time) and which weekdays.

Day = US cash close to US cash close (16:00 New York, 13:00 on half days), using Dukascopy CFD minute bars.
Big day = close-to-close move of 2% or more.
Move start = the turning point the move ran from: for a sell-off, the highest price between the previous
close and this close; for a rally, the lowest. Everything after that point is the move.
"""
import sys, json
import numpy as np, pandas as pd, pandas_market_calendars as mcal

THRESH = float(sys.argv[3]) if len(sys.argv) > 3 else 0.02
UK = "Europe/London"
WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]
BUCKETS = ["US after-hours (close to 23:00 UK)", "Asia (23:00 to 07:00 UK)", "Europe morning (07:00 to 12:00 UK)",
           "US pre-open (12:00 UK to US open)", "US open, first 30 min", "US 30 to 60 min",
           "US midday (to 1 hour before close)", "US last hour"]

def load(path):
    z = np.load(path)
    scale = 1000.0
    df = pd.DataFrame({"o": z["o"] / scale, "h": z["h"] / scale, "l": z["l"] / scale, "c": z["c"] / scale},
                      index=pd.to_datetime(z["t"], unit="s", utc=True))
    return df[~df.index.duplicated()]

def bucket(ts, prev_close, open_, close):
    uk, pcuk, opuk = ts.tz_convert(UK), prev_close.tz_convert(UK), open_.tz_convert(UK)
    if ts < open_:
        if uk.date() == pcuk.date() and uk.hour < 23:
            return BUCKETS[0]
        if uk.date() < opuk.date() or uk.hour < 7:
            return BUCKETS[1]
        return BUCKETS[2] if uk.hour < 12 else BUCKETS[3]
    m = (ts - open_) / pd.Timedelta(minutes=1)
    if m < 30: return BUCKETS[4]
    if m < 60: return BUCKETS[5]
    if ts < close - pd.Timedelta(hours=1): return BUCKETS[6]
    return BUCKETS[7]

def analyse(path, name):
    df = load(path)
    sched = mcal.get_calendar("NYSE").schedule(df.index[0].date().isoformat(), df.index[-1].date().isoformat())
    rows, prev = [], None
    for d, (op, cl) in sched[["market_open", "market_close"]].iterrows():
        last = df.loc[:cl - pd.Timedelta(minutes=1)].tail(1)
        if last.empty or (cl - last.index[0]) > pd.Timedelta(minutes=10):
            prev = None; continue
        px = last["c"].iloc[0]
        if prev is not None:
            pcl, ppx = prev
            w = df.loc[pcl:cl - pd.Timedelta(minutes=1)].iloc[1:]  # bars after the previous close bar
            r = px / ppx - 1
            row = {"date": d.date(), "wd": WD[d.weekday()], "ret": r, "big": abs(r) >= THRESH}
            if row["big"] and len(w):
                down = r < 0
                hi = max(ppx, w["h"].max()); lo = min(ppx, w["l"].min())
                if down:
                    t0 = w["h"].idxmax() if w["h"].max() > ppx else pcl
                    ext = hi
                else:
                    t0 = w["l"].idxmin() if w["l"].min() < ppx else pcl
                    ext = lo
                row.update(start_utc=t0, start_uk=t0.tz_convert(UK).strftime("%a %H:%M"),
                           bucket=bucket(t0, pcl, op, cl) if t0 != pcl else BUCKETS[0],
                           counter_move=(ext / ppx - 1))
                # share of the close-to-close move made in each session (log terms)
                lp = np.log(w["c"]); base = np.log(ppx)
                sess = w.index.map(lambda t: bucket(t, pcl, op, cl))
                tot = np.log(px) - base
                prevp = base; share = {}
                for b in BUCKETS:
                    seg = lp[sess == b]
                    if len(seg):
                        share[b] = (seg.iloc[-1] - prevp) / tot; prevp = seg.iloc[-1]
                    else:
                        share[b] = 0.0
                row["share"] = share
            rows.append(row)
        prev = (last.index[0], px)
    return pd.DataFrame(rows)

if __name__ == "__main__":
    res = analyse(sys.argv[1], sys.argv[2])
    res.to_pickle(f"/tmp/{sys.argv[2]}.pkl")
    print(sys.argv[2], len(res), "days;", res.big.sum(), "big")

"""Big S&P 500 / Nasdaq 100 days: when the move started (UK time) and which weekdays.

Data: Dukascopy CFD 1-minute bars, which trade ~23h a day, so the overnight move that shows up as a
gap on SPY/QQQ at 2:30 UK is visible here minute by minute.

Each US trading day D is split into:
  overnight = previous US close (16:00 New York) -> US open (09:30 New York)   [the SPY/QQQ "gap"]
  session   = US open -> US close                                              [cash session]
Two big-day definitions:
  close-to-close  |prev close -> close| >= 2%  (gap included)
  open-to-close   |open -> close| >= 2%        (cash session only, gap excluded)
Move start = the turning point the move ran from (the highest price before a sell-off, the lowest
before a rally), searched over the window the definition covers.
"""
import sys
import numpy as np, pandas as pd, pandas_market_calendars as mcal

THRESH = 0.02
UK = "Europe/London"
WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]
BUCKETS = ["US after-hours (close to 23:00 UK)", "Weekend reopen (Sun evening UK)", "Asia (23:00 to 07:00 UK)",
           "Europe morning (07:00 to 12:00 UK)", "US pre-open (12:00 UK to US open)", "US open, first 30 min",
           "US 30 to 60 min", "US midday (to 1 hour before close)", "US last hour"]

def bucket(ts, prev_close, open_, close):
    uk, pcuk, opuk = ts.tz_convert(UK), prev_close.tz_convert(UK), open_.tz_convert(UK)
    if ts < open_:
        if uk.date() == pcuk.date() and uk.hour < 23:
            return BUCKETS[0]
        if (uk.date() - pcuk.date()).days >= 2 and uk.date() < opuk.date():
            return BUCKETS[1]                       # Sunday evening reopen after a weekend/holiday
        if uk.date() < opuk.date() or uk.hour < 7:
            return BUCKETS[2]
        return BUCKETS[3] if uk.hour < 12 else BUCKETS[4]
    m = (ts - open_) / pd.Timedelta(minutes=1)
    if m < 30: return BUCKETS[5]
    if m < 60: return BUCKETS[6]
    if ts < close - pd.Timedelta(hours=1): return BUCKETS[7]
    return BUCKETS[8]

def turn(w, ref_t, ref_px, down):
    """Time and price of the turning point the move ran from."""
    if down:
        return (w["h"].idxmax(), w["h"].max()) if w["h"].max() > ref_px else (ref_t, ref_px)
    return (w["l"].idxmin(), w["l"].min()) if w["l"].min() < ref_px else (ref_t, ref_px)

def shares(w, ref_px, end_px, sess):
    lp, prevp, tot, out = np.log(w["c"]), np.log(ref_px), np.log(end_px / ref_px), {}
    for b in BUCKETS:
        seg = lp[sess == b]
        out[b] = 0.0 if not len(seg) else (seg.iloc[-1] - prevp) / tot
        if len(seg): prevp = seg.iloc[-1]
    return out

def analyse(series):
    """series: dict of bar frames from data.load_futures / data.load_cfd."""
    from data import days, session_close
    rows, prev_cl = [], None
    for d, op, cl, s in days(series):
        pc = prev_cl; prev_cl = cl
        if pc is None or (cl - pc) > pd.Timedelta(days=5):
            continue
        pcl, ppx = session_close(s, pc)
        ecl, px = session_close(s, cl)
        sess = s.loc[op:cl - pd.Timedelta(minutes=1)]
        if pcl is None or ecl is None or len(sess) < 30 or (sess.index[0] - op) > pd.Timedelta(minutes=5):
            continue
        w = s.loc[pcl:cl - pd.Timedelta(minutes=1)].iloc[1:]
        opx = sess["o"].iloc[0]
        r, on, oc = px / ppx - 1, opx / ppx - 1, px / opx - 1
        pre = w.loc[:op - pd.Timedelta(minutes=1)]
        row = {"date": d.date(), "wd": WD[d.weekday()], "ret": r, "overnight": on, "session": oc,
               "big_cc": abs(r) >= THRESH, "big_oc": abs(oc) >= THRESH, "open_uk": op.tz_convert(UK).strftime("%H:%M"),
               "prev_close": ppx, "open": opx, "close": px, "high": sess["h"].max(), "low": sess["l"].min(),
               "on_high": pre["h"].max() if len(pre) else opx, "on_low": pre["l"].min() if len(pre) else opx}
        if row["big_cc"]:
            t0, ext = turn(w, pcl, ppx, r < 0)
            lab = np.array([bucket(t, pcl, op, cl) for t in w.index])
            row.update(cc_start_uk=t0.tz_convert(UK).strftime("%a %H:%M"), cc_start_hour=t0.tz_convert(UK).hour,
                       cc_bucket=BUCKETS[0] if t0 == pcl else bucket(t0, pcl, op, cl),
                       cc_counter=ext / ppx - 1, cc_share=shares(w, ppx, px, lab))
        if row["big_oc"]:
            t0, ext = turn(sess.iloc[1:], op, opx, oc < 0)
            row.update(oc_start_uk=t0.tz_convert(UK).strftime("%a %H:%M"), oc_start_hour=t0.tz_convert(UK).hour,
                       oc_bucket=bucket(t0, pcl, op, cl), oc_start_min=(t0 - op) / pd.Timedelta(minutes=1),
                       oc_counter=ext / opx - 1)
        rows.append(row)
    return pd.DataFrame(rows)

if __name__ == "__main__":
    from data import load_futures, load_cfd
    src = sys.argv[1]
    series = load_cfd(src) if src.endswith(".npz") else load_futures(src.split(":")[1], src.split(":")[0])
    res = analyse(series)
    res.to_pickle(sys.argv[2])
    print(len(res), "days;", res.big_cc.sum(), "big close-to-close;", res.big_oc.sum(), "big open-to-close")

"""Ed's '2.5-day puke' theory: after a big sell-off, buy at UK lunchtime (12:00 UK) on day 3 and hold 1-2 days.

Day 1 = the sell-off day (a US session ending at the 4pm New York close). Day 2, day 3 = the next trading days.
Entry = futures price at 12:00 UK on the entry day (front contract of that day). Exits = US close of the
entry day, the next day and the day after. All prices from the same contract as the entry.
Base rate = the same entry and exits on every day in the sample.
"""
import sys, numpy as np, pandas as pd
from data import load_futures, days, session_close

def at_uk(s, d, hhmm):
    t = pd.Timestamp(f"{d.date()} {hhmm}", tz="Europe/London").tz_convert("UTC")
    x = s.loc[t - pd.Timedelta(minutes=15):t - pd.Timedelta(minutes=1)]
    return x["c"].iloc[-1] if len(x) else np.nan

def build(root):
    series = load_futures(root, "../data")
    rows = []
    for d, op, cl, s in days(series):
        iid = next(k for k, v in series.items() if v is s)
        rows.append({"date": d, "op": op, "cl": cl, "iid": iid})
    T = pd.DataFrame(rows)
    # prices for each day from each of the contracts we might need (front of that day and of the day before)
    out = []
    for i, r in T.iterrows():
        rec = {"date": r.date.date(), "iid": r.iid}
        s = series[r.iid]
        rec["p12"] = at_uk(s, r.date, "12:00")
        rec["close"] = session_close(s, r.cl)[1]
        # forward closes of the same contract for k = 1, 2, 3 days
        for k in (1, 2, 3):
            if i + k < len(T):
                rec[f"close_f{k}"] = session_close(s, T.cl.iloc[i + k])[1]
        # previous closes of this contract for back returns
        for k in (1, 2, 3):
            if i - k >= 0:
                rec[f"close_b{k}"] = session_close(s, T.cl.iloc[i - k])[1]
        out.append(rec)
    return pd.DataFrame(out)

if __name__ == "__main__":
    for root in sys.argv[1:]:
        build(root).to_pickle(f"/tmp/{root}_px.pkl"); print(root, "done")

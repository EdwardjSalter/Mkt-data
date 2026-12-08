"""Per-day prices at fixed New York times (front contract): 10:00, 13:55, 14:30, 15:30."""
import sys, pandas as pd
from data import load_futures, days
NY = "America/New_York"
for root in sys.argv[1:]:
    series = load_futures(root, "../data"); out = []
    for d, op, cl, s in days(series):
        rec = {"date": d.date()}
        for lab, hm in [("p1000", "10:00"), ("p1355", "13:55"), ("p1430", "14:30"), ("p1530", "15:30")]:
            t = pd.Timestamp(f"{d.date()} {hm}", tz=NY).tz_convert("UTC")
            x = s.loc[t - pd.Timedelta(minutes=10):t - pd.Timedelta(minutes=1)]
            rec[lab] = x["c"].iloc[-1] if len(x) and t < cl else float("nan")
        out.append(rec)
    pd.DataFrame(out).to_pickle(f"/tmp/{root}_pts.pkl"); print(root, "done")

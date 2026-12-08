"""Price one hour before the US close, and at 12:00 UK, per day (front contract)."""
import sys, pandas as pd
from data import load_futures, days
for root in sys.argv[1:]:
    series = load_futures(root, "../data"); out = []
    for d, op, cl, s in days(series):
        x = s.loc[cl - pd.Timedelta(minutes=70):cl - pd.Timedelta(minutes=61)]
        out.append({"date": d.date(), "p_lh": x["c"].iloc[-1] if len(x) else float("nan")})
    pd.DataFrame(out).to_pickle(f"/tmp/{root}_lh.pkl"); print(root, "done")

"""For each big close-to-close day: when the move was first half done (and stayed so through the close is not required)."""
import sys, numpy as np, pandas as pd
from data import load_futures, days, session_close
from big_days import bucket, BUCKETS, UK
def run(root, res):
    series = load_futures(root, "../data"); big = set(res[res.big_cc].date)
    out, prev = [], None
    for d, op, cl, s in days(series):
        pc, prev = prev, cl
        if d.date() not in big or pc is None: continue
        pcl, ppx = session_close(s, pc); _, px = session_close(s, cl)
        w = s.loc[pcl:cl - pd.Timedelta(minutes=1)].iloc[1:]
        tot = px / ppx - 1; prog = (w["c"] / ppx - 1) / tot
        t = prog[prog >= 0.5].index[0]
        out.append({"date": d.date(), "down": tot < 0, "half_bucket": bucket(t, pcl, op, cl), "half_hour": t.tz_convert(UK).hour,
                    "never_against": (w["h"].max() <= ppx) if tot < 0 else (w["l"].min() >= ppx)})
    return pd.DataFrame(out)
if __name__ == "__main__":
    for root in ["ES", "NQ"]:
        h = run(root, pd.read_pickle(f"/tmp/{root}.pkl")); h.to_pickle(f"/tmp/{root}_half.pkl")
        print(root, len(h), "never traded against the move:", round(100 * h.never_against.mean()), "%")
        print((h.half_bucket.value_counts(normalize=True) * 100).reindex(BUCKETS).fillna(0).round(0).to_dict())

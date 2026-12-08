import sys, numpy as np, pandas as pd
def prep(root):
    px = pd.read_pickle(f"/tmp/{root}_px.pkl").reset_index(drop=True)
    res = pd.read_pickle(f"/tmp/{root}.pkl")[["date", "ret"]]
    d = px.merge(res, on="date", how="left")
    d["ret"] = d["ret"].fillna(0)
    d["vol20"] = d.ret.rolling(20).std()
    d["hv"] = d.vol20.rank(pct=True) >= 0.8
    d["cum20max"] = d.close.rolling(20).max()
    for k, c in [(0, "close"), (1, "close_f1"), (2, "close_f2")]:
        d[f"h{k}"] = d[c] / d.p12 - 1
    return d

def triggers(d):
    dn2 = d.ret <= -0.02; dn3 = d.ret <= -0.03
    fresh = dn2 & ~dn2.shift(1, fill_value=False).rolling(4, min_periods=1).max().astype(bool)
    dd = (d.close / d.cum20max - 1) <= -0.05
    dd_first = dd & ~dd.shift(1, fill_value=False).rolling(10, min_periods=1).max().astype(bool)
    return {"2%+ down day": dn2, "2%+ down day, first in 5 days": fresh, "3%+ down day": dn3,
            "Close 5%+ below 20-day high (first time in 10 days)": dd_first}

def table(d, root):
    rows = []
    def add(label, idx, n_ev=None):
        x = d.loc[[i for i in idx if i in d.index]].dropna(subset=["h0", "h1", "h2"])
        rows.append({"Index": root, "Entry": label, "Cases": len(x),
                     "To that close: avg %": 100 * x.h0.mean(), "up %": 100 * (x.h0 > 0).mean(),
                     "+1 day: avg %": 100 * x.h1.mean(), "+1 up %": 100 * (x.h1 > 0).mean(),
                     "+2 days: avg %": 100 * x.h2.mean(), "+2 up %": 100 * (x.h2 > 0).mean()})
    add("Any day (base)", d.index)
    add("Any high-volatility day (base)", d.index[d.hv])
    for tname, m in triggers(d).items():
        ev = d.index[m]
        for off, lab in [(0, "day 1"), (1, "day 2"), (2, "day 3"), (3, "day 4")]:
            add(f"{tname} -> buy 12:00 UK {lab}", ev + off)
    return pd.DataFrame(rows)

def path(d, root):
    out = []
    for tname, m in triggers(d).items():
        ev = d.index[m]; P = []; low = []
        for e in ev:
            if e + 4 >= len(d): continue
            base = d.close.iloc[e]
            pts = {"d2 12:00": d.p12.iloc[e + 1], "d2 close": d.close_f1.iloc[e], "d3 12:00": d.p12.iloc[e + 2],
                   "d3 close": d.close_f2.iloc[e], "d4 close": d.close_f3.iloc[e]}
            if any(pd.isna(v) for v in pts.values()): continue
            # day 5 close via day 2's contract forward 3
            pts["d5 close"] = d.close_f3.iloc[e + 1] * (d.close_f1.iloc[e] / d.close.iloc[e + 1]) if not pd.isna(d.close_f3.iloc[e + 1]) else np.nan
            v = {k: 100 * (p / base - 1) for k, p in pts.items()}
            P.append(v); low.append(min(v, key=lambda k: v[k] if not pd.isna(v[k]) else 9e9))
        P = pd.DataFrame(P)
        out.append({"Index": root, "Trigger": tname, "Cases": len(P), **{f"avg {k}": P[k].mean() for k in P},
                    **{f"low at {k} %": 100 * (pd.Series(low) == k).mean() for k in P}})
    return pd.DataFrame(out)

if __name__ == "__main__":
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    for root in ["ES", "NQ"]:
        d = prep(root)
        print(table(d, root).round(2).to_string()); print(path(d, root).round(2).T.to_string())

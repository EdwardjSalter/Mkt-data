"""After a 2%+ day (T), what separates days where T+1 (or T+2) moves 1.5%+ the SAME way from the rest?

Every feature is expressed in the direction of day T's move (s = +1 for a rally, -1 for a sell-off), so
"closed at the extreme" means at the low for a sell-off and at the high for a rally.
Each feature is a simple yes/no split. A feature counts only if it points the same way in both halves of the
sample (2016-2021 and 2022-2026), as a guard against fitting noise in a small number of cases.
"""
import numpy as np, pandas as pd

def frame(root):
    r = pd.read_pickle(f"/tmp/{root}.pkl").set_index("date")
    lh = pd.read_pickle(f"/tmp/{root}_lh.pkl").set_index("date")
    d = r.join(lh)
    d["s"] = np.sign(d.ret)
    d["r1"], d["r2"] = d.ret.shift(-1), d.ret.shift(-2)
    d["on1"] = d.overnight.shift(-1)          # T+1 move from T close to T+1 US open (known at 2:30 UK)
    d["sess1"] = d.session.shift(-1)
    d["vol20"] = d.ret.rolling(20).std() * np.sqrt(252)
    d["ma50"] = d.close.rolling(50).mean()
    d["chg20"] = d.close.shift(1) / d.close.shift(21) - 1
    d["big"] = d.ret.abs() >= 0.02
    d["yr"] = pd.to_datetime(d.index).year
    return d

def features(e):
    s = e.s
    loc = np.where(s < 0, (e.high - e.close) / (e.high - e.low), (e.close - e.low) / (e.high - e.low))
    F = {
        "Closed in the extreme 20% of the day's range (at the low for a sell-off)": loc >= 0.8,
        "Closed away from the extreme (bottom half of the range in the move's direction)": loc < 0.5,
        "Move was 3%+": e.ret.abs() >= 0.03,
        "US session moved the same way as the day (not a gap that recovered)": (e.session * s) > 0,
        "Most of the move came in the US session (over 60%)": (e.session / e.ret) > 0.6,
        "Last hour moved further the same way": ((e.close / e.p_lh - 1) * s) > 0,
        "Last hour moved 0.5%+ the same way": ((e.close / e.p_lh - 1) * s) >= 0.005,
        "Prior 20 days already moving the same way": (e.chg20 * s) > 0,
        "On the 'trend' side of the 50-day average (below it for a sell-off)": ((e.close / e.ma50 - 1) * s) > 0,
        "20-day realised volatility above 20% (a VIX-like 20+)": e.vol20 > 0.20,
        "20-day realised volatility above 30%": e.vol20 > 0.30,
        "Previous day moved the same way": (e.ret.shift(0) * 0 + e["prev_same"]) > 0,
        "Another 2%+ day the same way in the previous 5 days": e["prior_big_same"],
        "Day T was a Friday": e.wd == "Fri",
        "Next morning (T+1 by 2:30 UK) already 0.5%+ the same way": (e.on1 * s) >= 0.005,
        "Next morning (T+1 by 2:30 UK) already 0.5%+ the other way": (e.on1 * s) <= -0.005,
    }
    return {k: pd.Series(np.asarray(v, dtype=bool), index=e.index) for k, v in F.items()}

def run(root):
    d = frame(root)
    d["prev_same"] = d.ret.shift(1) * np.sign(d.ret)
    bigdir = np.sign(d.ret).where(d.big, 0)
    d["prior_big_same"] = [((bigdir.iloc[max(0, i - 5):i] == np.sign(d.ret.iloc[i])) ).any() for i in range(len(d))]
    out = []
    for side, sgn in [("down", -1), ("up", 1)]:
        e = d[d.big & (d.s == sgn)].dropna(subset=["r1", "r2"]).copy()
        e["ft1"] = (e.r1 * e.s) >= 0.015
        e["ft2"] = (e.r2 * e.s) >= 0.015
        e["rev1"] = (e.r1 * e.s) <= -0.015
        e["h1"] = e.yr <= 2021
        base = {"Index": root, "Side": side, "Feature": "ALL big days", "Yes n": len(e),
                "T+1 same way % (yes)": 100 * e.ft1.mean(), "T+1 same way % (no)": np.nan,
                "T+2 same way % (yes)": 100 * e.ft2.mean(), "T+2 same way % (no)": np.nan,
                "T+1 other way % (yes)": 100 * e.rev1.mean(), "T+1 other way % (no)": np.nan,
                "T+1 lift 2016-21": np.nan, "T+1 lift 2022-26": np.nan, "T+2 lift 2016-21": np.nan, "T+2 lift 2022-26": np.nan}
        out.append(base)
        for name, f in features(e).items():
            y, n = e[f], e[~f]
            row = {"Index": root, "Side": side, "Feature": name, "Yes n": len(y),
                   "T+1 same way % (yes)": 100 * y.ft1.mean(), "T+1 same way % (no)": 100 * n.ft1.mean(),
                   "T+2 same way % (yes)": 100 * y.ft2.mean(), "T+2 same way % (no)": 100 * n.ft2.mean(),
                   "T+1 other way % (yes)": 100 * y.rev1.mean(), "T+1 other way % (no)": 100 * n.rev1.mean()}
            for h, lab in [(True, "2016-21"), (False, "2022-26")]:
                yy, nn = e[f & (e.h1 == h)], e[~f & (e.h1 == h)]
                for k in ("1", "2"):
                    row[f"T+{k} lift {lab}"] = 100 * (yy[f"ft{k}"].mean() - nn[f"ft{k}"].mean()) if len(yy) >= 5 and len(nn) >= 5 else np.nan
            out.append(row)
    return pd.DataFrame(out), d

if __name__ == "__main__":
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 60)
    for root in ["ES", "NQ"]:
        t, _ = run(root); t.to_pickle(f"/tmp/{root}_ft.pkl")
        print(t.drop(columns=["Index"]).round(0).to_string())

"""Direction on FOMC and CPI days vs all other days, with a random-sample (permutation) test,
and FOMC days split by policy regime and by decision."""
import numpy as np, pandas as pd
from known_signals import dates
rng = np.random.default_rng(7)
REGIMES = [("Hiking cycle", "2016-01-01", "2018-12-31"), ("On hold", "2019-01-01", "2019-06-30"),
           ("Cutting cycle", "2019-07-01", "2020-03-31"), ("On hold", "2020-04-01", "2022-02-28"),
           ("Hiking cycle", "2022-03-01", "2023-07-31"), ("On hold", "2023-08-01", "2024-08-31"),
           ("Cutting cycle", "2024-09-01", "2025-12-31"), ("On hold", "2026-01-01", "2026-08-31"),
           ("Hiking cycle", "2026-09-01", "2026-12-31")]

def regime(t):
    for name, a, b in REGIMES:
        if pd.Timestamp(a) <= t <= pd.Timestamp(b): return name

def perm_p(all_ret, sample, fn, n=20000):
    """Share of random same-size samples of days whose statistic is at least as far from the all-day value."""
    obs = fn(sample); centre = fn(all_ret); k = len(sample); vals = all_ret.values
    sims = np.array([fn(pd.Series(rng.choice(vals, k, replace=False))) for _ in range(n)])
    return float((np.abs(sims - centre) >= abs(obs - centre)).mean())

up = lambda x: (x > 0).mean(); avg = lambda x: x.mean(); big = lambda x: (x.abs() >= 0.02).mean()

def run(root):
    r = pd.read_pickle(f"/tmp/{root}.pkl"); r.index = pd.to_datetime(r.date)
    fomc, cpi = dates("../dates/fomc.txt"), dates("../dates/cpi.txt")
    ch = pd.read_csv("../dates/fed_changes.txt", comment="#", sep=" ", header=None, names=["eff", "bp"], parse_dates=["eff"])
    dec = {}
    for t in fomc:
        hit = ch[(ch.eff > t) & (ch.eff <= t + pd.Timedelta(days=3))]
        dec[t] = "Hike" if len(hit) and hit.bp.iloc[0] > 0 else ("Cut" if len(hit) else "Hold")
    rows = []
    def add(label, m, period=None):
        base = r.ret if period is None else r.ret[period]
        x = r.ret[m]
        rows.append({"Index": root, "Days": label, "n": len(x), "up %": 100 * up(x), "avg %": 100 * avg(x), "2%+ %": 100 * big(x),
                     "p up": perm_p(base, x, up), "p avg": perm_p(base, x, avg), "p 2%+": perm_p(base, x, big)})
    fm, cm = r.index.isin(fomc), r.index.isin(cpi)
    add("All days", np.ones(len(r), bool))
    for per, lab in [(None, "2016-26"), (r.index.year <= 2021, "2016-21"), (r.index.year >= 2022, "2022-26")]:
        p = np.ones(len(r), bool) if per is None else per
        add(f"FOMC days {lab}", fm & p, None if per is None else p)
        add(f"CPI days {lab}", cm & p, None if per is None else p)
        add(f"Other days {lab}", ~fm & ~cm & p, None if per is None else p)
    for rg in ["Hiking cycle", "Cutting cycle", "On hold"]:
        m = fm & np.array([regime(t) == rg for t in r.index]); add(f"FOMC, {rg}", m)
    for dc in ["Hike", "Cut", "Hold"]:
        m = fm & np.array([dec.get(t) == dc for t in r.index]); add(f"FOMC, decision: {dc}", m)
    for rg in ["Hiking cycle", "Cutting cycle", "On hold"]:
        m = cm & np.array([regime(t) == rg for t in r.index]); add(f"CPI, {rg}", m)
    return pd.DataFrame(rows), dec

if __name__ == "__main__":
    pd.set_option("display.width", 250)
    for root in ["ES", "NQ"]:
        t, dec = run(root); t.to_pickle(f"/tmp/{root}_fomc.pkl"); print(t.round(2).to_string())
    print(pd.Series(dec).value_counts())

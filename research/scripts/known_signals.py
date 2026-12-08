"""Tests of well-known equity-index effects on ES/NQ futures, 2016-2026.
All returns in %, close = US cash close (4pm New York), open = 9:30 New York. Same contract within each day.
Each test reports cases, average return, % positive, and the same for both halves (2016-21, 2022-26).
"""
import numpy as np, pandas as pd, pandas_market_calendars as mcal

def load(root):
    r = pd.read_pickle(f"/tmp/{root}.pkl").set_index("date")
    p = pd.read_pickle(f"/tmp/{root}_pts.pkl").set_index("date")
    d = r.join(p)
    d.index = pd.to_datetime(d.index)
    d["idx"] = (1 + d.ret).cumprod()               # roll-free index level built from same-contract daily returns
    d["h1"] = d.index.year <= 2021
    return d

def stat(x):
    x = x.dropna()
    return {"n": len(x), "avg %": 100 * x.mean(), "up %": 100 * (x > 0).mean()} if len(x) else {"n": 0, "avg %": np.nan, "up %": np.nan}

def row(name, x, h1, base=None):
    a, b, c = stat(x), stat(x[h1]), stat(x[~h1])
    return {"Test": name, "n": a["n"], "avg %": a["avg %"], "up %": a["up %"],
            "avg 16-21": b["avg %"], "avg 22-26": c["avg %"], "up 16-21": b["up %"], "up 22-26": c["up %"]}

def dates(path):
    return pd.to_datetime([t for line in open(path) if not line.startswith("#") for t in line.split()])

def run(root):
    d = load(root); R = []
    nxt = lambda s: s.shift(-1)
    # 1 Overnight vs session
    R.append(row("All days: overnight (9pm to 2:30 UK)", d.overnight, d.h1))
    R.append(row("All days: US session (2:30 to 9pm UK)", d.session, d.h1))
    for lab, m in [("big sell-off", d.ret <= -0.02), ("big rally", d.ret >= 0.02)]:
        R.append(row(f"After a {lab}: next overnight", nxt(d.overnight)[m], d.h1[m]))
        R.append(row(f"After a {lab}: next session", nxt(d.session)[m], d.h1[m]))
    # 2 Intraday momentum (Gao et al.): first half hour (prev close -> 10:00) predicts last half hour (15:30 -> 16:00)
    first = d.p1000 / d.prev_close - 1; last = d.close / d.p1530 - 1
    sig = np.sign(first) * last
    R.append(row("Last 30 min, all days (base)", last, d.h1))
    R.append(row("Last 30 min traded in the direction of the first 30 min", sig, d.h1))
    big = first.abs() >= first.abs().quantile(0.8)
    R.append(row("  same, when the first 30 min move is in its top fifth", sig[big], d.h1[big]))
    hv = d.ret.rolling(20).std().rank(pct=True) >= 0.8
    R.append(row("  same, on high-volatility days", sig[hv], d.h1[hv]))
    # 3 Turn of month and pre-holiday
    sched = mcal.get_calendar("NYSE").schedule("2016-01-01", "2026-12-31").index
    s = pd.Series(sched, index=sched); m = s.dt.to_period("M")
    pos = s.groupby(m).cumcount(); rev = s.groupby(m).cumcount(ascending=False)
    tom_days = set(s[(rev == 0) | (pos <= 2)])
    tom = d.index.isin(tom_days)
    R.append(row("Turn of month (last day to day 3): daily return", d.ret[tom], d.h1[tom]))
    R.append(row("Other days: daily return", d.ret[~tom], d.h1[~tom]))
    nxt_sess = pd.Series(sched[1:], index=sched[:-1])
    bdays = pd.bdate_range("2016-01-01", "2026-12-31")
    pre_hol = [t for t, n in nxt_sess.items() if len(bdays[(bdays > t) & (bdays < n)]) > 0]
    ph = d.index.isin(pre_hol)
    R.append(row("Day before a market holiday: daily return", d.ret[ph], d.h1[ph]))
    # 4 FOMC and CPI
    fomc = dates("../dates/fomc.txt"); cpi = dates("../dates/cpi.txt")
    fm = d.index.isin(fomc); cm = d.index.isin(cpi)
    pre = d.p1355 / d.prev_close - 1; post = d.close / d.p1355 - 1
    R.append(row("FOMC day: prior close to 1:55pm NY (6:55pm UK, pre-announcement)", pre[fm], d.h1[fm]))
    R.append(row("Other days: same window", pre[~fm], d.h1[~fm]))
    R.append(row("FOMC day: 1:55pm NY to close (the reaction)", post[fm], d.h1[fm]))
    R.append(row("Day after FOMC: daily return", nxt(d.ret)[fm], d.h1[fm]))
    big_any = d.ret.abs() >= 0.02
    for lab, mk in [("FOMC day", fm), ("Day after FOMC", pd.Series(fm, index=d.index).shift(1, fill_value=False).values), ("CPI day", cm), ("Other days", ~fm & ~cm)]:
        R.append({"Test": f"Big-day rate (2%+): {lab}", "n": int(mk.sum()), "avg %": 100 * big_any[mk].mean(), "up %": np.nan,
                  "avg 16-21": 100 * big_any[mk & d.h1].mean(), "avg 22-26": 100 * big_any[mk & ~d.h1].mean(), "up 16-21": np.nan, "up 22-26": np.nan})
    # 5 Opex
    third_fri = [t for t in sched if t.weekday() == 4 and 15 <= t.day <= 21]
    # holiday-shifted opex (Thursday) when 3rd Friday is closed
    for y in range(2016, 2027):
        for mo in range(1, 13):
            fr = [t for t in pd.date_range(f"{y}-{mo:02d}-15", f"{y}-{mo:02d}-21") if t.weekday() == 4][0]
            if fr not in set(sched) and fr - pd.Timedelta(days=1) in set(sched):
                third_fri.append(fr - pd.Timedelta(days=1))
    wk = d.index.to_period("W-FRI")
    opex_wk = set(pd.DatetimeIndex(third_fri).to_period("W-FRI"))
    ow = wk.isin(opex_wk); aw = (wk - 1).isin(opex_wk)
    quad = set(pd.DatetimeIndex([t for t in third_fri if t.month in (3, 6, 9, 12)]).to_period("W-FRI"))
    qw = wk.isin(quad); qaw = (wk - 1).isin(quad)
    for lab, mk in [("Opex week", ow), ("Week after opex", aw), ("Quad-witching week", qw), ("Week after quad witching", qaw), ("Other weeks", ~ow & ~aw)]:
        R.append(row(f"{lab}: daily return", d.ret[mk], d.h1[mk]))
        R.append({"Test": f"{lab}: average size of daily move", "n": int(mk.sum()), "avg %": 100 * d.ret.abs()[mk].mean(), "up %": np.nan,
                  "avg 16-21": 100 * d.ret.abs()[mk & d.h1].mean(), "avg 22-26": 100 * d.ret.abs()[mk & ~d.h1].mean(), "up 16-21": np.nan, "up 22-26": np.nan})
    # 6 Connors-style mean reversion, on a roll-free index
    up = d.idx.diff().clip(lower=0); dn = (-d.idx.diff()).clip(lower=0)
    rsi2 = 100 - 100 / (1 + up.ewm(alpha=1/2, adjust=False).mean() / dn.ewm(alpha=1/2, adjust=False).mean())
    ma200 = d.idx.rolling(200).mean(); above = d.idx > ma200
    fwd5 = d.idx.shift(-5) / d.idx - 1; fwd1 = nxt(d.ret)
    three_dn = (d.ret < 0) & (d.ret.shift(1) < 0) & (d.ret.shift(2) < 0)
    R.append(row("Any day: next 1 day (base)", fwd1, d.h1)); R.append(row("Any day: next 5 days (base)", fwd5, d.h1))
    for lab, mk in [("2-day RSI under 10, above 200-day", (rsi2 < 10) & above), ("2-day RSI under 10, below 200-day", (rsi2 < 10) & ~above & ma200.notna()),
                    ("3 down closes, above 200-day", three_dn & above), ("3 down closes, below 200-day", three_dn & ~above & ma200.notna())]:
        R.append(row(f"{lab}: next 1 day", fwd1[mk], d.h1[mk])); R.append(row(f"{lab}: next 5 days", fwd5[mk], d.h1[mk]))
    return pd.DataFrame(R), d

def divergence(dE, dN):
    j = dE[["ret"]].join(dN[["ret"]], lsuffix="_es", rsuffix="_nq", how="inner")
    j["h1"] = j.index.year <= 2021
    j["n_es"], j["n_nq"] = j.ret_es.shift(-1), j.ret_nq.shift(-1)
    R = []
    for lab, mk in [("Nasdaq 2%+ down, S&P down under 1%", (j.ret_nq <= -0.02) & (j.ret_es > -0.01)),
                    ("Nasdaq 2%+ up, S&P up under 1%", (j.ret_nq >= 0.02) & (j.ret_es < 0.01)),
                    ("Both down 2%+", (j.ret_nq <= -0.02) & (j.ret_es <= -0.02)),
                    ("Both up 2%+", (j.ret_nq >= 0.02) & (j.ret_es >= 0.02)),
                    ("Nasdaq beat S&P by 1.5%+ (any day)", (j.ret_nq - j.ret_es) >= 0.015),
                    ("Nasdaq lagged S&P by 1.5%+ (any day)", (j.ret_nq - j.ret_es) <= -0.015)]:
        x = j[mk]
        R.append({"Test": lab, "n": len(x), "next day S&P avg %": 100 * x.n_es.mean(), "next day Nasdaq avg %": 100 * x.n_nq.mean(),
                  "next Nasdaq minus S&P avg %": 100 * (x.n_nq - x.n_es).mean(), "Nasdaq beat S&P next day %": 100 * (x.n_nq > x.n_es).mean(),
                  "n 16-21 / 22-26": f"{int(x.h1.sum())} / {int((~x.h1).sum())}",
                  "Nasdaq-S&P next 16-21": 100 * (x.n_nq - x.n_es)[x.h1].mean(), "Nasdaq-S&P next 22-26": 100 * (x.n_nq - x.n_es)[~x.h1].mean()})
    R.append({"Test": "All days (base)", "n": len(j), "next day S&P avg %": 100 * j.n_es.mean(), "next day Nasdaq avg %": 100 * j.n_nq.mean(),
              "next Nasdaq minus S&P avg %": 100 * (j.n_nq - j.n_es).mean(), "Nasdaq beat S&P next day %": 100 * (j.n_nq > j.n_es).mean(),
              "n 16-21 / 22-26": "", "Nasdaq-S&P next 16-21": np.nan, "Nasdaq-S&P next 22-26": np.nan})
    return pd.DataFrame(R)

if __name__ == "__main__":
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 70)
    out = {}
    for root in ["ES", "NQ"]:
        t, d = run(root); out[root] = d; t.to_pickle(f"/tmp/{root}_known.pkl")
        print("=====", root); print(t.round(3).to_string())
    dv = divergence(out["ES"], out["NQ"]); dv.to_pickle("/tmp/div.pkl"); print(dv.round(3).to_string())

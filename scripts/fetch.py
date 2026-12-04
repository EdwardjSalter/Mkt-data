"""Pull prices from Yahoo Finance and write data.json for the page."""
import json, time, calendar, datetime as dt, urllib.request, urllib.parse, sys

TICKERS = [
    # (yahoo symbol, display name, group, note)
    ("NQ=F", "Nasdaq 100", "Indices", "futures"),
    ("ES=F", "S&P 500", "Indices", "futures"),
    ("^FTSE", "FTSE 100", "Indices", ""),
    ("^STOXX50E", "Euro Stoxx 50", "Indices", ""),
    ("^GDAXI", "DAX", "Indices", ""),
    ("CL=F", "Crude (WTI)", "Commodities & crypto", "futures"),
    ("GC=F", "Gold", "Commodities & crypto", "futures"),
    ("SI=F", "Silver", "Commodities & crypto", "futures"),
    ("BTC-USD", "Bitcoin", "Commodities & crypto", ""),
    ("SMH", "SMH", "Stocks", "semis ETF"),
    ("NVDA", "Nvidia", "Stocks", ""),
    ("ANT", "Anthropic", "Stocks", ""),
    ("MAU.TO", "Montage", "Stocks", "Toronto"),
]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}


def get(sym, rng, interval, prepost=False):
    q = urllib.parse.urlencode({"range": rng, "interval": interval, "includePrePost": str(prepost).lower()})
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?{q}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.load(r)["chart"]["result"][0]
        except Exception as e:
            err = e
            time.sleep(2 + attempt * 3)
    raise err


def closes(res):
    ts = res.get("timestamp") or []
    cl = res["indicators"]["quote"][0].get("close") or []
    return [(t, c) for t, c in zip(ts, cl) if c is not None]


def close_on_or_before(series, when):
    best = None
    for t, c in series:
        if t <= when:
            best = c
        else:
            break
    return best


def pct(now, then):
    if now is None or not then:
        return None
    return round((now / then - 1) * 100, 2)


def one(sym, name, group, note):
    daily = get(sym, "2y", "1d")
    meta = daily["meta"]
    series = closes(daily)
    first = series[0][0] if series else None
    price = meta.get("regularMarketPrice")
    intraday = get(sym, "1d", "1m", prepost=True)
    im = intraday["meta"]
    last_close = im.get("regularMarketPrice") or price
    prev = im.get("previousClose") or im.get("chartPreviousClose")
    now = int(time.time())
    tp = im.get("currentTradingPeriod", {})
    reg, pre = tp.get("regular", {}), tp.get("pre", {})
    pre_price = None
    if reg.get("start", 0) <= now < reg.get("end", 0):
        state = "open"
    elif pre.get("start", 0) <= now < pre.get("end", 0):
        state = "pre"
        pts = [p for p in closes(intraday) if p[0] >= pre.get("start", 0)]
        pre_price = pts[-1][1] if pts else None
    else:
        state = "closed"
    if state == "pre" and pre_price is not None:
        # before the open, Yahoo's previousClose is the session before last;
        # pre-market moves are measured against the last regular close.
        live, day = pre_price, pct(pre_price, last_close)
    else:
        if state == "pre":
            state = "closed"  # e.g. Toronto: no pre-market trades
        live = last_close
        # closed with no pre-market: leave today's change blank rather than repeat yesterday's
        day = pct(last_close, prev) if state == "open" else None
    # period changes compare the latest price (pre-market if trading) to older daily closes
    year = dt.datetime.fromtimestamp(now, dt.timezone.utc).year
    def ago(days):
        return close_on_or_before(series, now - days * 86400)
    ytd_ref = close_on_or_before(series, calendar.timegm((year, 1, 1, 0, 0, 0)) - 1)
    periods = {}
    for key, days in (("1w", 7), ("1m", 30), ("6m", 182), ("1y", 365)):
        ref = ago(days)
        since_listing = first is not None and first > now - days * 86400
        periods[key] = {"pct": pct(live, series[0][1] if since_listing else ref), "since_listing": since_listing}
    ytd_listing = first is not None and ytd_ref is None
    periods["ytd"] = {"pct": pct(live, series[0][1] if ytd_listing else ytd_ref), "since_listing": ytd_listing}
    return {
        "symbol": sym, "name": name, "group": group, "note": note,
        "currency": meta.get("currency"), "exchange": meta.get("fullExchangeName"),
        "price": live, "state": state, "last_close": last_close,
        "day": day, **periods,
    }


def main(out):
    rows, errors = [], []
    for t in TICKERS:
        try:
            rows.append(one(*t))
        except Exception as e:
            errors.append(f"{t[0]}: {e}")
            rows.append({"symbol": t[0], "name": t[1], "group": t[2], "error": True})
        time.sleep(0.4)
    with open(out, "w") as f:
        json.dump({"updated": int(time.time()), "rows": rows, "errors": errors}, f, indent=1)
    print(f"wrote {len(rows)} rows, {len(errors)} errors", *errors, sep="\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data.json")

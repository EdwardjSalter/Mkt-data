"""Pull prices from Finnhub and write data.json for the page.

Finnhub's free plan covers US stocks/ETFs and crypto only, so indices and
commodities use US-listed ETFs as stand-ins (see ROWS). It has no price
history on the free plan either, so history.json keeps daily closes: it was
seeded once and this script adds each day's close as it goes.

Needs the FINNHUB_KEY environment variable (a GitHub Actions secret).
"""
import asyncio, json, os, re, sys, time, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo

# (Finnhub symbol or None, display name, what it is)
ROWS = [
    ("QQQ", "Nasdaq 100", "QQQ ETF"),
    ("SPY", "S&P 500", "SPY ETF"),
    ("EWU", "FTSE 100", "EWU ETF, USD"),
    ("FEZ", "Euro Stoxx 50", "FEZ ETF, USD"),
    ("EWG", "DAX", "EWG ETF, USD"),
    ("BINANCE:BTCUSDT", "Bitcoin", "USD"),
    ("USO", "Crude oil", "USO ETF"),
    ("GLD", "Gold", "GLD ETF"),
    ("SLV", "Silver", "SLV ETF"),
    ("SMH", "SMH", "Semis ETF"),
    (None, "MAU.TO", "Toronto, no free data"),
    ("ANT", "ANT", "Anthropic"),
    ("NVDA", "NVDA", "Nvidia"),
]
NY, UTC = ZoneInfo("America/New_York"), dt.timezone.utc
KEY = os.environ.get("FINNHUB_KEY", "").strip()
PERIODS = (("1w", 7), ("1m", 30), ("6m", 182), ("1y", 365))
WS_SECONDS = 60


def is_crypto(sym):
    return ":" in sym


def api(path, **params):
    url = f"https://finnhub.io/api/v1/{path}?" + urllib.parse.urlencode({**params, "token": KEY})
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


# Catalyst filter: only headlines naming a market-moving event.
MACRO = re.compile(r"\b(" + "|".join([
    r"CPI", r"PPI", r"PCE", r"inflation", r"payrolls?", r"non-?farm", r"jobs report", r"jobless claims",
    r"unemployment rate", r"Fed", r"FOMC", r"Powell", r"rate (?:cut|hike|decision)s?", r"interest rates?",
    r"ECB", r"Lagarde", r"Bank of England", r"BoE", r"Bank of Japan", r"BoJ", r"tariffs?", r"OPEC\+?",
    r"oil (?:supply|output|production)", r"GDP", r"recession", r"Treasury yields?", r"bond yields?",
    r"Warsh", r"trade (?:truce|deal|war|talks)", r"(?:government )?shutdown", r"crude", r"stock (?:build|draw)",
    r"^oil",
]) + r")\b", re.I)
EARNERS = re.compile(r"\b(Nvidia|Apple|Microsoft|Amazon|Alphabet|Google|Meta|Tesla|Broadcom|TSMC|Anthropic|AMD|Netflix)\b", re.I)
EARN = re.compile(r"\b(earnings|results|revenue|guidance|forecast)\b", re.I)
COMPANY_NEWS = {"NVDA": "Nvidia", "ANT": "Anthropic"}  # Finnhub free plan: North American listings only, so no MAU.TO
MOVE = 2.0       # % move needed before company headlines show
NEWS_HOURS = 24
NEWS_MAX = 8


def catalysts(now, moves, prev_news):
    """Low-noise headline list: macro events, big-company earnings, and news on our stocks when they move."""
    items, cutoff = {}, now - NEWS_HOURS * 3600
    for n in prev_news or []:
        if n["t"] >= cutoff:
            items[n["url"]] = n
    try:
        for n in api("news", category="general"):
            h = n.get("headline") or ""
            if n.get("datetime", 0) < cutoff or not h:
                continue
            if MACRO.search(h):
                tag = "Macro"
            elif EARNERS.search(h) and EARN.search(h):
                tag = "Earnings"
            else:
                continue
            items[n["url"]] = {"t": n["datetime"], "source": n.get("source", ""), "headline": h, "url": n["url"], "tag": tag}
    except Exception as e:
        print("news:", e)
    day = dt.datetime.fromtimestamp(now, UTC).date()
    for sym, name in COMPANY_NEWS.items():
        mv = moves.get(sym)
        if mv is None or abs(mv) < MOVE:
            continue
        try:
            got = api("company-news", symbol=sym, **{"from": (day - dt.timedelta(days=1)).isoformat(), "to": day.isoformat()})
            named = re.compile(rf"\b({re.escape(name)}|{re.escape(sym)})\b", re.I)
            got = [n for n in got if n.get("datetime", 0) >= cutoff and named.search(n.get("headline") or "")]
            for n in sorted(got, key=lambda n: -n["datetime"])[:2]:
                items[n["url"]] = {"t": n["datetime"], "source": n.get("source", ""), "headline": n["headline"], "url": n["url"],
                                   "tag": f"{sym} {mv:+.1f}%"}
        except Exception as e:
            print(f"company-news {sym}:", e)
    return sorted(items.values(), key=lambda n: -n["t"])[:NEWS_MAX]


def sofr_fixing(prev):
    """Latest SOFR fixing from the NY Fed's public API; keeps the previous value if the call fails."""
    try:
        with urllib.request.urlopen("https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json", timeout=20) as r:
            x = json.load(r)["refRates"][0]
        return {"rate": float(x["percentRate"]), "date": x["effectiveDate"]}
    except Exception as e:
        print("sofr:", e)
        return prev


def quote(sym):
    url = "https://finnhub.io/api/v1/quote?" + urllib.parse.urlencode({"symbol": sym, "token": KEY})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                q = json.load(r)
            if q.get("error"):
                raise RuntimeError(q["error"])
            return q
        except Exception as e:
            err = e
            time.sleep(2 + attempt * 3)
    raise err


async def listen(symbols, seconds):
    """Collect the last trade per symbol from Finnhub's websocket (catches pre-market trades)."""
    import websockets
    last = {}
    try:
        async with websockets.connect(f"wss://ws.finnhub.io?token={KEY}") as ws:
            for s in symbols:
                await ws.send(json.dumps({"type": "subscribe", "symbol": s}))
            end = time.time() + seconds
            while (left := end - time.time()) > 0:
                try:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), left))
                except asyncio.TimeoutError:
                    break
                for t in msg.get("data") or []:
                    if t["s"] not in last or t["t"] >= last[t["s"]][1]:
                        last[t["s"]] = [t["p"], t["t"] // 1000]
    except Exception as e:
        print("websocket:", e)
        last["_error"] = str(e)[:200]
    return last


def pct(now, then):
    if now is None or not then:
        return None
    return round((now / then - 1) * 100, 2)


def ema(xs, n):
    if len(xs) < n:
        return None
    e = sum(xs[:n]) / n
    k = 2 / (n + 1)
    for x in xs[n:]:
        e = x * k + e * (1 - k)
    return e


def sma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else None


def ema_series(xs, n):
    """EMA at each bar (None until n bars)."""
    out = [None] * len(xs)
    if len(xs) < n:
        return out
    e = sum(xs[:n]) / n
    out[n - 1] = e
    k = 2 / (n + 1)
    for i in range(n, len(xs)):
        e = xs[i] * k + e * (1 - k)
        out[i] = e
    return out


def sma_series(xs, n):
    out = [None] * len(xs)
    for i in range(n - 1, len(xs)):
        out[i] = sum(xs[i - n + 1:i + 1]) / n
    return out


def trend(fast, slow):
    """{'side': above/below, 'days': trading days since the last cross, 'more': True if no cross in the data}."""
    pairs = [(f, s) for f, s in zip(fast, slow) if f is not None and s is not None]
    if not pairs:
        return None
    side = lambda p: p[0] > p[1]
    now = side(pairs[-1])
    days = 0
    for p in reversed(pairs):
        if side(p) != now:
            break
        days += 1
    return {"side": "above" if now else "below", "days": days - 1 if days < len(pairs) else days, "more": days == len(pairs)}


def cross(fast, slow):
    if fast is None or slow is None:
        return None
    return "above" if fast > slow else "below"


def ref_close(hist, on_or_before):
    best = None
    for d in sorted(hist):
        if d <= on_or_before:
            best = hist[d]
        else:
            break
    return best


def main(out):
    if not KEY:
        sys.exit("FINNHUB_KEY is not set")
    now = time.time()
    ny = dt.datetime.fromtimestamp(now, NY)
    today_ny = ny.date().isoformat()
    mins = ny.hour * 60 + ny.minute
    weekday = ny.weekday() < 5
    session = "pre" if weekday and 240 <= mins < 570 else "open" if weekday and 570 <= mins < 960 else "closed"

    hist = json.load(open("history.json")) if os.path.exists("history.json") else {}
    try:
        prev = json.load(open(out))
    except Exception:
        prev = {}
    # pre-market trades seen earlier today, kept between runs because trades are sparse early on
    pre = {s: v for s, v in (prev.get("pre") or {}).items()
           if dt.datetime.fromtimestamp(v[1], NY).date().isoformat() == today_ny}

    us = [s for s, _, _ in ROWS if s and not is_crypto(s)]
    ws_info = None
    if session == "pre":
        got = asyncio.run(listen(us, WS_SECONDS))
        ws_info = {"symbols": sorted(k for k in got if k != "_error"), "error": got.pop("_error", None)}
        for s, (p, t) in got.items():
            tn = dt.datetime.fromtimestamp(t, NY)
            if tn.date().isoformat() == today_ny and 240 <= tn.hour * 60 + tn.minute < 570:
                pre[s] = [p, t]

    rows, errors, moves = [], [], {}
    for sym, name, note in ROWS:
        row = {"name": name, "note": note}
        if not sym:
            rows.append({**row, "state": "nodata"})
            continue
        try:
            q = quote(sym)
            c, pc, t = q.get("c"), q.get("pc"), q.get("t") or 0
            if not c:
                raise RuntimeError("no price")
            h = hist.setdefault(sym, {})
            if is_crypto(sym):
                h[dt.datetime.fromtimestamp(now, UTC).date().isoformat()] = c
                state, live, day = "open", c, pct(c, pc)
            else:
                qdate = dt.datetime.fromtimestamp(t, NY).date().isoformat()
                h[qdate] = c
                if session == "open" and qdate == today_ny:
                    state, live, day = "open", c, pct(c, pc)
                elif session == "pre" and sym in pre:
                    # before the open, the quote's c is the last regular close
                    state, live, day = "pre", pre[sym][0], pct(pre[sym][0], c)
                else:
                    state, live, day = "closed", c, None
            row.update(state=state, price=live, day=day)
            moves[sym] = day if day is not None else pct(c, pc)
            # moving-average crossovers on daily closes, with the latest price as today's bar
            xs = [h[d] for d in sorted(h)] + ([live] if state == "pre" else [])
            row["ma"] = {"3_8": trend(ema_series(xs, 3), ema_series(xs, 8)),
                         "8_21": trend(ema_series(xs, 8), ema_series(xs, 21)),
                         "20_50": trend(sma_series(xs, 20), sma_series(xs, 50)),
                         "50_200": trend(sma_series(xs, 50), sma_series(xs, 200))}
            today_key = max(h)
            past = {d: v for d, v in h.items() if d < today_key} or h
            first_day = min(past)
            base = dt.date.fromisoformat(today_key)
            for k, days in PERIODS:
                cut = (base - dt.timedelta(days=days)).isoformat()
                listing = cut < first_day
                row[k] = {"pct": pct(live, past[first_day] if listing else ref_close(past, cut)), "since_listing": listing}
            cut = dt.date(base.year - 1, 12, 31).isoformat()
            listing = cut < first_day
            row["ytd"] = {"pct": pct(live, past[first_day] if listing else ref_close(past, cut)), "since_listing": listing}
        except Exception as e:
            errors.append(f"{sym}: {e}")
            row["state"] = "error"
        rows.append(row)
        time.sleep(0.3)

    news = catalysts(now, moves, prev.get("news"))

    # keep ~400 days of closes
    keep = (dt.date.today() - dt.timedelta(days=400)).isoformat()
    for s in hist:
        hist[s] = {d: v for d, v in sorted(hist[s].items()) if d >= keep}
    with open("history.json", "w") as f:
        json.dump(hist, f, separators=(",", ":"), sort_keys=True)
    with open(out, "w") as f:
        json.dump({"updated": int(now), "news": news, "sofr": sofr_fixing(prev.get("sofr")), "session": session, "rows": rows, "pre": pre, "ws": ws_info, "errors": errors}, f, indent=1)
    print(f"session {session}; wrote {len(rows)} rows, {len(errors)} errors", *errors, sep="\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data.json")

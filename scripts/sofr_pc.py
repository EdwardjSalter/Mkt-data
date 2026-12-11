"""Fed path, FedWatch-style. Runs on Ed's PC (CME's site is not reachable from GitHub).

Reads CME's 30-day fed funds futures (ZQ) and 3M SOFR futures (SR3), 10-minute delayed, plus the
NY Fed's effective fed funds rate (EFFR), and writes fed.json to the repo through the GitHub API.

Fed path (same method as CME FedWatch): walk the FOMC meetings in order. Each ZQ contract settles
on that month's average EFFR. After a meeting, if the next month has no meeting, its contract is the
post-meeting rate; otherwise back it out of the meeting month's average: N*avg = d*pre + (N-d)*post.
Priced move = post-meeting rate minus today's effective rate, in bp. The peak is the meeting with
the biggest move either way; a daily record of it gives the 1d / 1W / 1M changes.
Also writes the 6th quarterly SR3 contract for the live list.

Needs only Python's standard library. The GitHub token (fine-grained, Contents read/write on
EdwardjSalter/Mkt-data only) is read from the MKT_GH_TOKEN environment variable.
    python sofr_pc.py          fetch and upload
    python sofr_pc.py --dry    fetch and print, upload nothing
"""
import base64
import calendar
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request

REPO = "EdwardjSalter/Mkt-data"
PATH = "fed.json"
CME = "https://www.cmegroup.com/CmeWS/mvc/quotes/v2/8462?isProtected"
ZQ = "https://www.cmegroup.com/CmeWS/mvc/quotes/v2/305?isProtected"
EFFR = "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json"
# FOMC decision days (the second day of each meeting). Add new years as the Fed publishes them;
# meetings past the last listed fed funds contract are skipped.
FOMC = ["2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28",
        "2027-09-15", "2027-11-17"]
UA = "mkt-data-sofr/1.0 (personal script)"
QUARTERS = 8      # two years of quarterly contracts on the chart
KEEP_DAYS = 400
MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def get(url, headers=None, data=None, method=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def third_wed(y, m):  # m is 1-12; months past 12 roll into the next year
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    d = dt.date(y, m, 1)
    return d + dt.timedelta(days=(2 - d.weekday()) % 7 + 14)


def label(y, m):
    a, b = dt.date(y, m, 1), third_wed(y, m + 3)
    if a.year == b.year:
        return f"{a:%b}–{b:%b} {b:%y}"
    return f"{a:%b} {a:%y}–{b:%b} {b:%y}"


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def sixth(quotes):
    """The 6th quarterly still trading (counting one whose quarter has begun), with its day change."""
    qs = []
    for q in quotes:
        mon, _, yr = q.get("expirationMonth", "").partition(" ")
        if mon in MON and yr.isdigit() and (MON.index(mon) + 1) % 3 == 0:
            qs.append((int(yr), MON.index(mon) + 1, q))
    qs.sort(key=lambda t: t[:2])
    if len(qs) < 6:
        return None
    y, m, q = qs[5]
    last, prior = num(q.get("last")), num(q.get("priorSettle"))
    price = last or prior
    return {"code": q.get("expirationCode"), "month": f"{MON[m - 1].title()} {str(y)[2:]}", "q": label(y, m),
            "price": price, "prior": prior, "rate": round(100 - price, 4),
            "chg": round(price - prior, 4) if last and prior else 0.0, "traded": last is not None}


def prices(quotes):
    """{'2027-01': price} from a CME quotes list: last trade, else prior settle."""
    out = {}
    for q in quotes:
        mon, _, yr = q.get("expirationMonth", "").partition(" ")
        p = num(q.get("last")) or num(q.get("priorSettle"))
        if mon in MON and yr.isdigit() and p:
            out[f"{yr}-{MON.index(mon) + 1:02d}"] = p
    return out


def fed_path(zq, effr, effr_day, today):
    ym = lambda d: f"{d.year}-{d.month:02d}"
    mtgs = [dt.date.fromisoformat(m) for m in FOMC]
    by_month = {ym(m): m for m in mtgs}
    # Today's effective rate. If a meeting earlier this month moved rates and the EFFR we have is
    # from before it, take the rest of the month from this month's contract.
    r = effr
    cur, n = ym(today), calendar.monthrange(today.year, today.month)[1]
    m0 = by_month.get(cur)
    if m0 and m0 < today and effr_day <= m0 and cur in zq:
        r = (n * (100 - zq[cur]) - m0.day * effr) / (n - m0.day)
    base, out = r, []
    for m in (x for x in mtgs if x >= today):
        k, n = ym(m), calendar.monthrange(m.year, m.month)[1]
        nxt = ym(m + dt.timedelta(days=n - m.day + 1))
        if nxt not in by_month and nxt in zq:
            post = 100 - zq[nxt]
        elif k in zq and m.day < n:
            post = (n * (100 - zq[k]) - m.day * r) / (n - m.day)
        else:
            break
        out.append({"q": f"{m.day} {m:%b} {m:%y}", "date": m.isoformat(), "rate": round(post, 4),
                    "bp": round((post - base) * 100, 1)})
        r = post
    return round(base, 4), out


def gh(method, body=None):
    tok = os.environ.get("MKT_GH_TOKEN")
    if not tok:
        sys.exit("MKT_GH_TOKEN is not set")
    url = f"https://api.github.com/repos/{REPO}/contents/{PATH}"
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    if method == "GET":
        try:
            r = get(url + "?ref=main", hdr)
            return json.loads(base64.b64decode(r["content"])), r["sha"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}, None
            raise
    return get(url, hdr, json.dumps(body).encode(), "PUT")


def main():
    dry = "--dry" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    e = get(EFFR)["refRates"][0]
    effr, effr_day = float(e["percentRate"]), dt.date.fromisoformat(e["effectiveDate"])
    sr3 = get(CME)
    zq = get(ZQ)
    base, rows = fed_path(prices(zq.get("quotes") or []), effr, effr_day, now.date())
    if len(rows) < 3:
        sys.exit(f"CME gave too few fed funds prices ({len(rows)} meetings)")
    pk = max(rows, key=lambda r: abs(r["bp"]))

    old, sha = ({}, None) if dry else gh("GET")
    day = now.date().isoformat()
    # earlier records (no "m") were SOFR-based; start the record afresh for the fed funds method
    hist = [h for h in old.get("hist", []) if h.get("m") == "ff" and h["d"] != day][-KEEP_DAYS:]
    hist.append({"d": day, "peak": pk["bp"], "q": pk["q"], "m": "ff"})
    out = {"updated": now.isoformat(timespec="seconds"), "trade_date": zq.get("tradeDate"),
           "base": {"rate": base, "effr": effr, "date": e["effectiveDate"]},
           "path": rows, "sixth": sixth(sr3.get("quotes") or []),
           "peak": {"bp": pk["bp"], "q": pk["q"], "rate": pk["rate"]}, "hist": hist}
    if dry:
        print(json.dumps(out, indent=1))
        return
    if old.get("path") == rows and old.get("sixth") == out["sixth"] and old.get("base") == out["base"] and old.get("hist") == hist:
        print(now.strftime("%H:%M"), "no change")
        return
    body = {"message": "Update Fed path", "branch": "main",
            "content": base64.b64encode(json.dumps(out, indent=1).encode()).decode()}
    if sha:
        body["sha"] = sha
    gh("PUT", body)
    print(now.strftime("%H:%M"), f"peak {pk['bp']:+.0f}bp {pk['q']}, base {base}")


if __name__ == "__main__":
    main()

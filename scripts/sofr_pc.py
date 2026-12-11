"""Fed path from 3M SOFR futures. Runs on Ed's PC (CME's site is not reachable from GitHub).

Reads CME's quotes for 3-Month SOFR futures (10-minute delayed) and today's SOFR fixing from the
NY Fed, works out how much is priced for each coming quarter, and writes fed.json to the repo
through the GitHub API, so the page can draw it.

Method (Ed's): for each quarterly contract whose 3-month reference period has not started yet,
implied rate = 100 - price; priced move = implied rate - SOFR fixing, in bp. The peak is the
quarter with the biggest move either way. A daily record of the peak gives the 1d / 1W / 1M changes.

Needs only Python's standard library. The GitHub token (fine-grained, Contents read/write on
EdwardjSalter/Mkt-data only) is read from the MKT_GH_TOKEN environment variable.
    python sofr_pc.py          fetch and upload
    python sofr_pc.py --dry    fetch and print, upload nothing
"""
import base64
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request

REPO = "EdwardjSalter/Mkt-data"
PATH = "fed.json"
CME = "https://www.cmegroup.com/CmeWS/mvc/quotes/v2/8462?isProtected"
NYFED = "https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json"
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


def path(quotes, sofr, today):
    out = []
    for q in quotes:
        mon, _, yr = q.get("expirationMonth", "").partition(" ")
        if mon not in MON or not yr.isdigit():
            continue
        y, m = int(yr), MON.index(mon) + 1
        if m % 3 or third_wed(y, m) <= today:  # quarterlies whose quarter is still ahead
            continue
        price = num(q.get("last")) or num(q.get("priorSettle"))
        if not price:
            continue
        rate = 100 - price
        out.append({"q": label(y, m), "code": q.get("expirationCode"), "start": third_wed(y, m).isoformat(),
                    "price": price, "rate": round(rate, 4), "bp": round((rate - sofr) * 100, 1),
                    "traded": num(q.get("last")) is not None})
    out.sort(key=lambda r: r["start"])
    return out[:QUARTERS]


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
    s = get(NYFED)["refRates"][0]
    sofr = float(s["percentRate"])
    cme = get(CME)
    rows = path(cme.get("quotes") or [], sofr, now.date())
    if len(rows) < 3:
        sys.exit(f"CME gave too few quarterly prices ({len(rows)})")
    pk = max(rows, key=lambda r: abs(r["bp"]))

    old, sha = ({}, None) if dry else gh("GET")
    day = now.date().isoformat()
    hist = [h for h in old.get("hist", []) if h["d"] != day][-KEEP_DAYS:]
    hist.append({"d": day, "peak": pk["bp"], "q": pk["q"]})
    out = {"updated": now.isoformat(timespec="seconds"), "trade_date": cme.get("tradeDate"),
           "sofr": {"rate": sofr, "date": s["effectiveDate"]},
           "path": rows, "sixth": sixth(cme.get("quotes") or []), "peak": {"bp": pk["bp"], "q": pk["q"]}, "hist": hist}
    if dry:
        print(json.dumps(out, indent=1))
        return
    if old.get("path") == rows and old.get("sixth") == out["sixth"] and old.get("sofr") == out["sofr"] and old.get("hist") == hist:
        print(now.strftime("%H:%M"), "no change")
        return
    body = {"message": "Update Fed path", "branch": "main",
            "content": base64.b64encode(json.dumps(out, indent=1).encode()).decode()}
    if sha:
        body["sha"] = sha
    gh("PUT", body)
    print(now.strftime("%H:%M"), f"peak {pk['bp']:+.0f}bp {pk['q']}, SOFR {sofr}")


if __name__ == "__main__":
    main()

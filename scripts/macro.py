"""Macro data calendar: latest value, period and next release for each series, written to macro.json.

All sources are free and official, no keys needed:
  US data       FRED (St Louis Fed) CSV downloads
  Euro area     Eurostat API (HICP incl. flash estimates, unemployment, GDP) + Eurostat release calendar
  UK            ONS time series JSON (gives its own next release date)
  Germany jobs  Bundesbank API (BA registered unemployment, seasonally adjusted)
  Policy rates  NY Fed, ECB, Norges Bank, Bank of England, SNB, RBA; BoJ from the fallback in macro_dates.json
  Dates         scripts/macro_dates.json for US releases, BA and central bank meetings (refresh yearly)
PMIs are S&P Global's and have no free feed, so they show the (approximate) release date only.

Usage: python scripts/macro.py macro.json
A series that fails keeps its previous value from macro.json, marked stale.
"""
import csv, datetime as dt, io, json, os, re, sys, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

UA = {"User-Agent": "mkt-data macro calendar (github.com/EdwardjSalter/mkt-data)", "Accept": "*/*"}
LON = ZoneInfo("Europe/London")
TODAY = dt.datetime.now(LON).date()
HERE = os.path.dirname(os.path.abspath(__file__))
DATES = json.load(open(os.path.join(HERE, "macro_dates.json")))
ESTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def get(url, accept=None):
    h = dict(UA)
    if accept:
        h["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
        return r.read().decode("utf-8-sig", "replace")


def month_label(y, m):
    return f"{MON[m - 1]} {y % 100:02d}"


# ---------- sources: each returns dict(value, prev, period[, released, next]) ----------

def fred(sid, how):
    """how: yoy (12-month % change of an index), level, diff (change, thousands)."""
    start = (TODAY - dt.timedelta(days=800)).isoformat()
    rows = [r for r in csv.reader(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}")))][1:]
    obs = [(dt.date.fromisoformat(d), float(v)) for d, v in rows if v not in (".", "")]
    by = dict(obs)

    def calc(i):
        d, v = obs[i]
        if how == "level":
            return v
        if how == "diff":  # only against the month before (FRED skips months that were never published)
            pd_, pv = obs[i - 1]
            return v - pv if (d.year * 12 + d.month) - (pd_.year * 12 + pd_.month) == 1 else None
        base = by.get(d.replace(year=d.year - 1))
        return None if base is None else (v / base - 1) * 100

    d = obs[-1][0]
    period = f"Q{(d.month - 1) // 3 + 1} {d.year % 100:02d}" if sid.endswith("Q225SBEA") else month_label(d.year, d.month)
    return {"value": calc(len(obs) - 1), "prev": calc(len(obs) - 2), "period": period}


def eurostat(ds, filt, geos=("EA", "EA21", "EA20")):
    """Latest two observations of a one-series Eurostat query (first geo that has data)."""
    for g in geos:
        q = urllib.parse.urlencode([("lastTimePeriod", 2), ("geo", g)] + list(filt.items()))
        j = json.loads(get(f"{ESTAT}{ds}?{q}"))
        times = sorted(j["dimension"]["time"]["category"]["index"].items(), key=lambda kv: kv[1])
        vals = [j["value"].get(str(i)) for _, i in times]  # every other dimension has size 1
        pts = [(t, v) for (t, _), v in zip(times, vals) if v is not None]
        if not pts:
            continue
        t = pts[-1][0]
        if "-Q" in t:
            period = f"{t[-2:]} {t[2:4]}"
        else:
            period = month_label(int(t[:4]), int(t[5:7]))
        flash = (j.get("status") or {}).get(str(times[-1][1])) == "e"
        return {"value": pts[-1][1], "prev": pts[-2][1] if len(pts) > 1 else None, "period": period, "flash": flash}
    raise ValueError(f"no data for {ds} {filt}")


def ons(path):
    j = json.loads(get(f"https://www.ons.gov.uk{path}/data"))
    obs = j["months"] or j["quarters"]
    last, prev = obs[-1], obs[-2]
    p = last["date"]  # "2026 OCT" or "2026 Q3"
    y, rest = p.split()
    period = f"{rest} {y[2:]}" if rest.startswith("Q") else month_label(int(y), MON.index(rest.title()) + 1)
    out = {"value": float(last["value"]), "prev": float(prev["value"]), "period": period,
           "released": j["description"]["releaseDate"][:10]}
    try:
        nxt = dt.datetime.strptime(j["description"]["nextRelease"], "%d %B %Y").date()
        if nxt >= TODAY:
            out["next"] = nxt.isoformat()
    except (KeyError, ValueError):
        pass
    return out


def ons_latest(*paths):
    """Same series published in several ONS datasets (e.g. GDP first estimate vs quarterly accounts): take the newest."""
    best = None
    for p in paths:
        try:
            r = ons(p)
        except Exception:
            continue
        if best is None or r["released"] > best["released"]:
            best = r
    if best is None:
        raise ValueError("no ONS data")
    return best


def bbk_unemp_change():
    txt = get("https://api.statistiken.bundesbank.de/rest/data/BBDL1/M.DE.Y.UNE.UBA000.A0000.A01.D00.0.ABA.A?lastNObservations=3&format=csv",
              accept="text/csv")
    obs = [(a, float(b)) for a, b, *_ in csv.reader(io.StringIO(txt)) if re.fullmatch(r"\d{4}-\d{2}", a or "") and b]
    (_, v0), (_, v1), (t, v2) = obs[-3:]
    return {"value": v2 - v1, "prev": v1 - v0, "period": month_label(int(t[:4]), int(t[5:]))}


# ---------- policy rates ----------

def fed_rate():
    r = json.loads(get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json"))["refRates"][0]
    return {"value": r["targetRateTo"], "lo": r["targetRateFrom"]}


def ecb_rate():
    txt = get("https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?lastNObservations=1&format=csvdata")
    row = list(csv.DictReader(io.StringIO(txt)))[-1]
    return {"value": float(row["OBS_VALUE"])}


def norges_rate():
    txt = get("https://data.norges-bank.no/api/data/IR/B.KPRA.SD.?lastNObservations=1&format=csv")
    row = list(csv.DictReader(io.StringIO(txt), delimiter=";"))[-1]
    return {"value": float(row["OBS_VALUE"])}


def boe_rate():
    txt = get("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom="
              + (TODAY - dt.timedelta(days=60)).strftime("%d/%b/%Y") + "&Dateto=now&SeriesCodes=IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
    rows = [r for r in csv.reader(io.StringIO(txt)) if len(r) >= 2 and re.match(r"\d{2} \w{3} \d{4}", r[0])]
    return {"value": float(rows[-1][1])}


def snb_rate():
    txt = get("https://data.snb.ch/api/cube/snbgwdzid/data/csv/en")
    rows = [r for r in csv.reader(io.StringIO(txt), delimiter=";") if len(r) >= 3 and r[1].strip('"') == "LZ" and r[2].strip()]
    return {"value": float(rows[-1][2])}


def rba_rate():
    rows = list(csv.reader(io.StringIO(get("https://www.rba.gov.au/statistics/tables/csv/f1.1-data.csv"))))
    ids = next(r for r in rows if r and r[0] == "Series ID")
    col = ids.index("FIRMMCRTD")
    data = [r for r in rows if r and re.match(r"\d{2}-\w{3}-\d{4}", r[0]) and len(r) > col and r[col].strip()]
    return {"value": float(data[-1][col])}


def fallback_rate(key):
    f = DATES["_rates_fallback"][key]
    return {"value": f["rate"], "asof": f["asof"]}


# ---------- dates ----------

def eurostat_calendar():
    q = urllib.parse.urlencode({"theme": 0, "category": 0, "keywords": "", "isEuroindicator": "true", "authorInclude": "", "authorExclude": "",
                                "start": (TODAY - dt.timedelta(days=45)).isoformat() + "T00:00:00+01:00",
                                "end": (TODAY + dt.timedelta(days=150)).isoformat() + "T00:00:00+01:00", "timeZone": "Europe/Luxembourg"})
    return [(e["start"][:10], e["title"]) for e in json.loads(get("https://ec.europa.eu/eurostat/o/calendars/eventsJson?" + q))]


def around(dates):
    past = [d for d in dates if d < TODAY.isoformat()]
    fut = [d for d in dates if d >= TODAY.isoformat()]
    return (past[-1] if past else None), (fut[0] if fut else None)


def bdays_back(d, n):
    while n:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def nth_bday(y, m, n):
    d = dt.date(y, m, 1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    while n > 1:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def pmi_dates():
    """S&P Global doesn't publish a machine-readable calendar. Flash PMIs come out roughly 6 working days
    before month end; final services/composite on the 3rd working day. Approximate, shown with ~."""
    out = []
    for k in range(-2, 4):
        y, m = (TODAY.year * 12 + TODAY.month - 1 + k) // 12, (TODAY.month - 1 + k) % 12 + 1
        last = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
        while last.weekday() >= 5:
            last -= dt.timedelta(days=1)
        out += [bdays_back(last, 6 if m != 12 else 10).isoformat(), nth_bday(y, m, 3).isoformat()]
    return sorted(out)


# ---------- the table ----------

U = "/economy/inflationandpriceindices/timeseries"
G = [
    ("Headline inflation (CB target 2%)", [
        ("US PCE", "PCE DEFY", "yoy", lambda: fred("PCEPI", "yoy"), "us_pce", "https://fred.stlouisfed.org/series/PCEPI"),
        ("Italy (HICP)", "ITCPEY", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOTAL"}, ("IT",)), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("France (HICP)", "FRCPEECY", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOTAL"}, ("FR",)), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("Spain (HICP)", "SPCPEUYY", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOTAL"}, ("ES",)), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("Germany (HICP)", "GRCP20YY", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOTAL"}, ("DE",)), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("Euro area", "ECCPEST", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOTAL"}), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("US CPI", "CPI YOY", "yoy", lambda: fred("CPIAUCNS", "yoy"), "us_cpi", "https://fred.stlouisfed.org/series/CPIAUCNS"),
        ("UK CPI", "UKRPCJYR", "yoy", lambda: ons(U + "/d7g7/mm23"), "ons", "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23"),
    ]),
    ("Core inflation", [
        ("US core PCE", "PCE CYOY", "yoy", lambda: fred("PCEPILFE", "yoy"), "us_pce", "https://fred.stlouisfed.org/series/PCEPILFE"),
        ("Euro area core", "CPEXEMUY", "yoy", lambda: eurostat("prc_hicp_minr", {"unit": "RCH_A", "coicop18": "TOT_X_NRG_FOOD"}), "es_flash", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"),
        ("US core CPI", "CPI XYOY", "yoy", lambda: fred("CPILFENS", "yoy"), "us_cpi", "https://fred.stlouisfed.org/series/CPILFENS"),
        ("UK core CPI", "UKHCA9IQ", "yoy", lambda: ons(U + "/dko8/mm23"), "ons", "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/dko8/mm23"),
    ]),
    ("Central bank policy rates", [
        ("RBA", "RBATCTR", "rate", rba_rate, "rba", "https://www.rba.gov.au/statistics/cash-rate/"),
        ("FOMC", "FDTRFTRL", "range", fed_rate, "fomc", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"),
        ("SNB", "SZLTDEP", "rate", snb_rate, "snb", "https://data.snb.ch/en/topics/snb/cube/snbgwdzid"),
        ("BoE", "UKBRBASE", "rate", boe_rate, "boe", "https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp"),
        ("Norges", "NOBRDEPA", "rate", norges_rate, "norges", "https://www.norges-bank.no/en/topics/Monetary-policy/Policy-rate/"),
        ("ECB depo", "EUORDEPO", "rate", ecb_rate, "ecb", "https://data.ecb.europa.eu/data/datasets/FM/FM.D.U2.EUR.4F.KR.DFR.LEV"),
        ("BoJ", "BOJDTR", "rate", None, "boj", "https://www.boj.or.jp/en/mopo/mpmdeci/index.htm"),
    ]),
    ("Growth", [
        ("US PMI", "MPMIUSCA", "pmi", None, "pmi", "https://www.pmi.spglobal.com/Public/Release/PressReleases"),
        ("UK PMI", "MPMIGBCA", "pmi", None, "pmi", "https://www.pmi.spglobal.com/Public/Release/PressReleases"),
        ("EU PMI", "MPMIEZCA", "pmi", None, "pmi", "https://www.pmi.spglobal.com/Public/Release/PressReleases"),
        ("US GDP q/q ann.", "GDP CQOQ", "pct", lambda: fred("A191RL1Q225SBEA", "level"), "us_gdp", "https://fred.stlouisfed.org/series/A191RL1Q225SBEA"),
        ("EU GDP q/q", "EUGNEMUQ", "pct", lambda: eurostat("namq_10_gdp", {"unit": "CLV_PCH_PRE", "s_adj": "SCA", "na_item": "B1GQ"}), "es_gdp", "https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table"),
        ("UK GDP y/y", "UKGRABIY", "pct", lambda: ons_latest("/economy/grossdomesticproductgdp/timeseries/ihyr/pn2", "/economy/grossdomesticproductgdp/timeseries/ihyr/qna"), "ons", "https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ihyr/qna"),
    ]),
    ("Employment & wage inflation", [
        ("NFP", "NFP TCH", "k", lambda: fred("PAYEMS", "diff"), "us_jobs", "https://fred.stlouisfed.org/series/PAYEMS"),
        ("US unemployment", "USURTOT", "pct", lambda: fred("UNRATE", "level"), "us_jobs", "https://fred.stlouisfed.org/series/UNRATE"),
        ("US AHE y/y", "AHE YOY%", "yoy", lambda: fred("CES0500000003", "yoy"), "us_jobs", "https://fred.stlouisfed.org/series/CES0500000003"),
        ("German unemp. chg", "GRUECHNG", "k", bbk_unemp_change, "de_unemp", "https://statistik.arbeitsagentur.de/"),
        ("EU unemployment", "UMRTEMU", "pct", lambda: eurostat("une_rt_m", {"s_adj": "SA", "age": "TOTAL", "unit": "PC_ACT", "sex": "T"}), "es_unemp", "https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table"),
        ("UK AWE 3m y/y", "UKAWMWHO", "yoy", lambda: ons("/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kac3/lms"), "ons", "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kac3/lms"),
        ("UK unemployment", "UKUEILOR", "pct", lambda: ons("/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms"), "ons", "https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms"),
    ]),
]
FALLBACK = {"BoJ": "boj", "BoE": "boe", "SNB": "snb", "RBA": "rba"}
ESTAT_CAL = {"es_flash": r"^Flash estimate inflation euro area", "es_unemp": r"^Unemployment", "es_gdp": r"GDP"}


def main(path):
    try:
        old = {r["name"]: r for g in json.load(open(path))["groups"] for r in g["rows"]}
    except Exception:
        old = {}
    try:
        cal = eurostat_calendar()
    except Exception as e:
        print("eurostat calendar failed:", e)
        cal = None
    pmi = pmi_dates()
    groups = []
    for title, rows in G:
        out_rows = []
        for name, bbg, kind, fn, sched, url in rows:
            row = {"name": name, "bbg": bbg, "kind": kind, "url": url}
            # value
            if fn is None and name in FALLBACK:
                row.update(fallback_rate(FALLBACK[name]))
            elif fn is not None:
                try:
                    row.update(fn())
                except Exception as e:
                    print(f"{name}: {e!r}")
                    row["err"] = repr(e)[:200]
                    if name in FALLBACK:
                        row.update(fallback_rate(FALLBACK[name]))
                    elif name in old and old[name].get("value") is not None:
                        row.update({k: old[name][k] for k in ("value", "prev", "period", "flash") if k in old[name]})
                        row["stale"] = True
            # dates
            last = nxt = None
            if sched in DATES:
                last, nxt = around(DATES[sched])
            elif sched in ESTAT_CAL:
                if cal is not None:
                    last, nxt = around(sorted(d for d, t in cal if re.search(ESTAT_CAL[sched], t)))
                elif name in old:
                    last, nxt = old[name].get("last"), old[name].get("next")
            elif sched == "ons":
                last, nxt = row.pop("released", None), row.pop("next", None)
            elif sched == "pmi":
                last, nxt = around(pmi)
                row["approx"] = True
            row.update(last=last, next=nxt)
            # a rate from the fallback file is unconfirmed once a meeting has passed since it was set
            if row.get("asof") and last and last > row["asof"]:
                row["unconfirmed"] = True
            out_rows.append(row)
        groups.append({"title": title, "rows": out_rows})
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "groups": groups},
              open(path, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "macro.json")

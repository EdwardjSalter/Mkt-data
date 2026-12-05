"""Download Dukascopy 1-minute BID candles for index CFDs and save as compressed numpy.

Dukascopy publishes one LZMA-compressed .bi5 file per UTC day:
  https://datafeed.dukascopy.com/datafeed/{SYM}/{YYYY}/{MM-1:02}/{DD:02}/BID_candles_min_1.bi5
Each record is 24 bytes, big-endian: uint32 seconds-from-midnight, int32 open, close, low, high, float32 volume.
"""
import lzma, struct, sys, time, datetime as dt, concurrent.futures as cf, urllib.request, urllib.error
import numpy as np

URL = "https://datafeed.dukascopy.com/datafeed/{s}/{y}/{m:02d}/{d:02d}/BID_candles_min_1.bi5"

def get(sym, day):
    url = URL.format(s=sym, y=day.year, m=day.month - 1, d=day.day)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-script"}), timeout=60) as r:
                raw = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return day, None
            time.sleep(2 ** attempt)
        except Exception:
            time.sleep(2 ** attempt)
    else:
        return day, "FAIL"
    if not raw:
        return day, None
    data = lzma.decompress(raw)
    n = len(data) // 24
    rec = np.frombuffer(data[: n * 24], dtype=np.dtype([("t", ">u4"), ("o", ">i4"), ("c", ">i4"), ("l", ">i4"), ("h", ">i4"), ("v", ">f4")]))
    base = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
    return day, (rec["t"].astype(np.int64) + base, rec["o"], rec["h"], rec["l"], rec["c"])

def main(sym, start, end, out):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    days = [d0 + dt.timedelta(i) for i in range((d1 - d0).days + 1)]
    parts, fails = [], []
    with cf.ThreadPoolExecutor(12) as ex:
        for day, res in ex.map(lambda d: get(sym, d), days):
            if res == "FAIL":
                fails.append(str(day))
            elif res is not None:
                parts.append(res)
    t = np.concatenate([p[0] for p in parts])
    cols = [np.concatenate([p[i] for p in parts]).astype(np.int32) for i in range(1, 5)]
    order = np.argsort(t)
    np.savez_compressed(out, t=t[order], o=cols[0][order], h=cols[1][order], l=cols[2][order], c=cols[3][order], fails=np.array(fails))
    print(sym, len(t), "minutes;", len(parts), "days with data;", len(fails), "failed:", fails[:20])

if __name__ == "__main__":
    main(*sys.argv[1:5])

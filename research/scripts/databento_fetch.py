"""Download CME E-mini S&P 500 (ES) and Nasdaq 100 (NQ) 1-minute bars from Databento.

Usage:  set DATABENTO_API_KEY=db-...   then   python databento_fetch.py [--cost-only]
Pulls the top two contracts by volume (ES.v.0, ES.v.1, NQ.v.0, NQ.v.1) so that on a roll day the
previous close of the same contract is available and the roll jump never counts as a move.
Prices are as traded (not back-adjusted). Times are UTC. Saves research/data/{ES,NQ}_m1_{year}.parquet.
"""
import os, sys, pathlib
import databento as db

START, END = "2016-01-01", "2026-12-08"
OUT = pathlib.Path(__file__).resolve().parents[1] / "data"
client = db.Historical(os.environ["DATABENTO_API_KEY"])

for root in ["ES", "NQ"]:
    syms = [f"{root}.v.0", f"{root}.v.1"]
    kw = dict(dataset="GLBX.MDP3", symbols=syms, stype_in="continuous", schema="ohlcv-1m", start=START, end=END)
    cost = client.metadata.get_cost(**kw)
    print(root, "estimated cost $%.2f" % cost, flush=True)
    if "--cost-only" in sys.argv:
        continue
    if cost > 40:
        sys.exit(f"{root} cost ${cost:.2f} is above the $40 safety limit; stopping.")
    store = client.timeseries.get_range(**kw)
    df = store.to_df(map_symbols=False)  # keeps instrument_id per row; front contract worked out later from volume
    OUT.mkdir(exist_ok=True)
    df = df[["instrument_id", "open", "high", "low", "close", "volume"]]
    for yr, part in df.groupby(df.index.year):  # one file per year keeps each well under GitHub's 100 MB limit
        part.to_parquet(OUT / f"{root}_m1_{yr}.parquet", compression="zstd")
    print(root, len(df), "rows", df.index.min(), "to", df.index.max(), flush=True)

# Mkt data

Phone-friendly market table: day, 1W, 1M, 6M, 1Y and YTD % change, with US pre-market shown as "Pre-open" before the open.

- `scripts/fetch.py` pulls quotes from Finnhub (free plan) and writes `data.json`. Indices and commodities use US-listed ETFs (QQQ, SPY, EWU, FEZ, EWG, USO, GLD, SLV) because the free plan has no indices, futures or Toronto listings. Pre-market prices come from Finnhub's trade websocket.
- `history.json` holds daily closes for the 1W–YTD columns (seeded once, then extended by each run).
- `.github/workflows/update.yml` runs every 5 minutes on `main` and commits both files. It needs the `FINNHUB_KEY` Actions secret.
- `index.html` is the page (GitHub Pages), with a live TradingView index list underneath.

To change the rows, edit `ROWS` in `scripts/fetch.py` (new symbols need history added to `history.json` for the longer periods).

## Macro calendar

- `scripts/macro.py` writes `macro.json` every 30 minutes (inside the same update job): latest value, previous, period and next release for inflation, policy rates, growth and jobs data, from free official sources (FRED, Eurostat, ONS, Bundesbank, NY Fed, ECB, Norges Bank, BoE, SNB, RBA). No keys needed.
- `scripts/macro_dates.json` holds hand-kept dates for US releases (BLS/BEA), German labour data (BA) and central bank meetings, plus fallback policy rates (BoJ always, others only if their source fails). Refresh it each December from the calendars listed in `_sources`. ONS and Eurostat dates are read live.
- PMIs are S&P Global's and have no free feed, so only approximate release dates show.

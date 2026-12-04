# Mkt data

Phone-friendly market table: day, 1W, 1M, 6M, 1Y and YTD % change for indices, commodities, crypto and a few stocks, with US pre-market shown before the open.

- `scripts/fetch.py` pulls prices from Yahoo Finance and writes `data.json`.
- `.github/workflows/update.yml` runs it every 5 minutes and commits the result.
- `index.html` is the page (served by GitHub Pages) and also embeds a live TradingView list.

To change the tickers, edit the `TICKERS` list in `scripts/fetch.py`.

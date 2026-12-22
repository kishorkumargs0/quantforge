# QuantForge backend

Streams live stock prices from Alpaca and serves them to the web app.

## Setup

Install [uv](https://docs.astral.sh/uv/), then add your Alpaca keys to a `.env` file in the repo root (see `.env.example`).

```
cd backend
uv sync
```

## Run

```
uv run pytest
uv run python -m quantforge.marketdata --feed test FAKEPACA
uv run python -m quantforge.marketdata
```

The test feed works any time. The default feed only has data while the market is open.

## API server

```
uv run quantforge-api
uv run quantforge-api --feed test FAKEPACA
```

Runs on http://127.0.0.1:8000. `GET /api/status` and `GET /api/watchlist` return JSON, and `/ws/market` pushes live updates.

`GET /api/bars/AAPL?range=1D` returns price history for a chart. The range can be `1D`, `5D`, `1M`, `6M` or `1Y`.

`GET /api/strategies` lists the strategies and their settings. `GET /api/signals/AAPL?range=6M&strategy=sma_cross` runs a strategy over that history and returns the buys and sells it would have made. Settings can be changed in the query, for example `&fast=10&slow=30`.

`GET /api/backtest/AAPL?range=1Y&strategy=sma_cross` replays a strategy over that history with $10,000. It buys whole shares at the next bar's open and pays 5 basis points of slippage on each fill. Change these with `&cash=` and `&slippage_bps=`.

`GET /api/risk` shows the Alpaca account next to the risk limits: $5,000 per order, 10% of equity per stock, 50% invested at most, a 2% daily loss stop and 5 stocks at once. `POST /api/risk/emergency-stop` with `{"active": true}` blocks every new order until it is turned off. The limits can be changed in `.env`, for example `RISK_MAX_ORDER_VALUE=2500`.

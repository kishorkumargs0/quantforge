# QuantForge backend

Streams live stock prices from Alpaca, runs strategies and the trading robot, and serves it all to the web app.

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

## Robot

`GET /api/robot` shows the robot, its recent decisions and its orders. `POST /api/robot` with `{"enabled": true, "strategy": "sma_cross"}` starts it and `{"enabled": false}` stops it. The robot starts off every time the server starts.

When it starts, it loads the last 5 days of 1-minute bars so the strategy has history, then watches each new bar for the watchlist. A buy signal sends a market order for as many whole shares as the risk limits allow. A sell signal sells the shares it can. Every order goes through the risk checks first, and orders still waiting to fill count against the limits so two quick signals can't spend the same cash twice. Signals outside market hours, or in the last 15 seconds before the close, are logged but not traded.

The server sets the paper account to no shorting and no margin when it starts, and checks again every 5 minutes. Set `ALPACA_APPLY_SAFE_CONFIG=false` to change those settings yourself on Alpaca instead. The robot won't trade until they are set. A live account's settings are never changed unless `ALLOW_LIVE_TRADING=true`.

Orders only go to the paper account unless `ALLOW_LIVE_TRADING=true` is in `.env` and the keys point at `https://api.alpaca.markets`. Leave it off until the robot has run on paper for a while.

Other settings: `ROBOT_STRATEGY` picks the default strategy and `ORDER_SYNC_SECONDS` sets how often order status is checked with Alpaca.

To keep a Mac from sleeping while the robot runs, start the server with `caffeinate -i uv run quantforge-api`.

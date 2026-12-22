# QuantForge

A personal trading terminal that streams live stock prices, tests trading strategies on historical data, and runs them automatically on a paper or live brokerage account with risk limits.

Work in progress. The live market data stream, the watchlist, price charts, two strategies, the backtester and the risk checks are done. Paper and live order handling are next.

## Structure

- `backend/` Python service (market data, and later strategies, risk and orders)
- `frontend/` React web app

## Getting started

1. Copy `.env.example` to `.env` and add your Alpaca API keys. Start with paper trading keys.
2. Follow the steps in [backend/README.md](backend/README.md), then [frontend/README.md](frontend/README.md).

Market data comes from Alpaca's free IEX feed, which covers one exchange, not the whole market.

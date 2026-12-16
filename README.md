# QuantForge

A personal trading terminal that streams live stock prices, tests trading strategies on historical data, and paper trades them with risk limits.

Work in progress. The live market data stream is done. The web dashboard, strategies, backtester and order handling are next.

## Structure

- `backend/` Python service (market data, and later strategies, risk and orders)

## Getting started

1. Copy `.env.example` to `.env` and add your Alpaca paper trading keys.
2. Follow the steps in [backend/README.md](backend/README.md).

Market data comes from Alpaca's free IEX feed, which covers one exchange, not the whole market.

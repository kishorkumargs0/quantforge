# QuantForge

A personal trading terminal that streams live stock prices, tests trading strategies on historical data, and runs them automatically on a paper trading account with risk limits.

Work in progress. The live market data stream, the watchlist, price charts, two strategies, the backtester, the risk checks and a robot that trades the paper account are done. A database for trade history and desktop apps for Mac and Windows are next.

## Structure

- `backend/` Python service (market data, strategies, backtests, risk checks, orders and the robot)
- `frontend/` React web app

## Getting started

1. Copy `.env.example` to `.env` and add your Alpaca API keys. Start with paper trading keys.
2. Follow the steps in [backend/README.md](backend/README.md), then [frontend/README.md](frontend/README.md).

Market data comes from Alpaca's free IEX feed, which covers one exchange, not the whole market.

This is a learning project, not financial advice. Live trading is off by default and hasn't been tested with real money.

## Authors

[Kishorkumar Ganapathy Sasikumar](https://github.com/kishorkumargs0) and [Kavya Barathy](https://github.com/kavyabarathy)

## License

[MIT](LICENSE)

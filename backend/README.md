# QuantForge backend

Streams live stock prices from Alpaca.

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

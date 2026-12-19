import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from quantforge.api.app import create_app
from quantforge.api.history import BarHistory, bar_json
from quantforge.api.signals import bar_from_json
from quantforge.api.service import MarketService
from quantforge.marketdata import AlpacaRest, Bar, MarketHub, MarketState, ReplaySource

DAY0 = datetime(2026, 7, 1, 4, 0, tzinfo=timezone.utc)


def daily_history(closes) -> BarHistory:
    raw = [
        {"t": (DAY0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"), "o": c, "h": c, "l": c, "c": c, "v": 1000}
        for i, c in enumerate(closes)
    ]
    body = json.dumps({"bars": raw, "next_page_token": None})
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    return BarHistory(AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex"))


def make_service() -> MarketService:
    return MarketService(MarketHub(ReplaySource([]), MarketState(stale_after=timedelta(seconds=15))), feed="iex", symbols=["AAPL"])


def client_with(history: BarHistory | None) -> TestClient:
    service = make_service()
    service.history = history
    return TestClient(create_app(service))


def test_lists_strategies_with_their_defaults():
    body = client_with(None).get("/api/strategies").json()
    assert [(s["name"], s["params"]) for s in body["strategies"]] == [
        ("sma_cross", {"fast": "20", "slow": "50"}),
        ("zscore", {"lookback": "20", "entry": "-2", "exit": "0"}),
    ]
    assert all(s["title"] and s["description"] for s in body["strategies"])


def test_runs_a_strategy_over_price_history():
    client = client_with(daily_history([10, 9, 8, 7, 9, 12, 8, 5, 4.5]))

    body = client.get("/api/signals/aapl?range=6M&strategy=sma_cross&fast=2&slow=3").json()

    assert (body["symbol"], body["range"], body["timeframe"], body["strategy"]) == ("AAPL", "6M", "1Day", "sma_cross")
    assert (body["params"], body["warmup"]) == ({"fast": "2", "slow": "3"}, 3)
    assert body["signals"] == [
        {"t": "2026-07-06T04:00:00+00:00", "side": "buy", "price": "12", "reason": "MA 2 crossed above MA 3"},
        {"t": "2026-07-08T04:00:00+00:00", "side": "sell", "price": "5", "reason": "MA 2 crossed below MA 3"},
    ]


def test_uses_default_parameters_when_none_are_given():
    closes = list(range(150, 90, -1)) + list(range(91, 150))
    body = client_with(daily_history(closes)).get("/api/signals/AAPL?range=6M").json()
    assert (body["strategy"], body["params"], body["warmup"]) == ("sma_cross", {"fast": "20", "slow": "50"}, 50)
    assert [(s["side"], s["reason"]) for s in body["signals"]] == [("buy", "MA 20 crossed above MA 50")]


@pytest.mark.parametrize(
    "query",
    [
        "strategy=momentum",
        "strategy=sma_cross&fast=x",
        "strategy=sma_cross&fast=60",
        "strategy=zscore&window=5",
        "range=2W",
        "name=x",
        "strategy=sma_cross&slow=10000000000000000000",
        "strategy=zscore&lookback=10000000000000000000",
        "strategy=zscore&lookback=3",
    ],
)
def test_rejects_bad_requests(query):
    res = client_with(daily_history([1, 2, 3])).get(f"/api/signals/AAPL?{query}")
    assert res.status_code == 422
    assert res.json()["detail"]


def test_history_failures_pass_through():
    assert client_with(None).get("/api/signals/AAPL").status_code == 503

    service = make_service()
    service.feed = "test"
    service.history = daily_history([1])
    assert TestClient(create_app(service)).get("/api/signals/FAKEPACA").status_code == 404

    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403, text="{}")))
    forbidden = BarHistory(AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex"))
    res = client_with(forbidden).get("/api/signals/AAPL")
    assert res.status_code == 502 and "403" in res.json()["detail"]


def test_bars_survive_the_round_trip_through_json():
    at = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
    bar = Bar("AAPL", Decimal("189.1"), Decimal("189.55"), Decimal("188.9999"), Decimal("189.2"), 1200, at, at)
    assert bar_from_json("AAPL", bar_json(bar)) == bar


def test_prices_too_large_to_compute_are_a_bad_gateway():
    res = client_with(daily_history(["1e500000", "2e500000", "3e500000"] * 8)).get("/api/signals/AAPL?range=6M&strategy=zscore&lookback=5&entry=-1.5")
    assert res.status_code == 502

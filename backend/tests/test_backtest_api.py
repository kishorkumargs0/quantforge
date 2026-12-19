import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from quantforge.api.app import create_app
from quantforge.api.history import BarHistory
from quantforge.api.service import MarketService
from quantforge.marketdata import AlpacaRest, MarketHub, MarketState, ReplaySource

DAY0 = datetime(2026, 7, 1, 4, 0, tzinfo=timezone.utc)


def client_for(closes, feed: str = "iex") -> TestClient:
    raw = [
        {"t": (DAY0 + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%SZ"), "o": c, "h": c, "l": c, "c": c, "v": 1000}
        for i, c in enumerate(closes)
    ]
    body = json.dumps({"bars": raw, "next_page_token": None})
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    service = MarketService(MarketHub(ReplaySource([]), MarketState(stale_after=timedelta(seconds=15))), feed=feed, symbols=["AAPL"])
    service.history = BarHistory(AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex"))
    return TestClient(create_app(service))


def test_backtests_a_strategy_over_price_history():
    client = client_for([10, 9, 8, 7, 9, 12, 8, 5, 4.5])

    body = client.get("/api/backtest/aapl?range=1Y&strategy=sma_cross&fast=2&slow=3&cash=1000&slippage_bps=0").json()

    assert (body["symbol"], body["range"], body["timeframe"], body["strategy"]) == ("AAPL", "1Y", "1Day", "sma_cross")
    assert body["params"] == {"fast": "2", "slow": "3"}
    assert body["settings"] == {"cash": "1000.00", "slippage_bps": "0"}
    assert body["trades"] == [
        {
            "entry_t": "2026-07-07T04:00:00+00:00",
            "entry_price": "8",
            "shares": 125,
            "exit_t": "2026-07-09T04:00:00+00:00",
            "exit_price": "4.5",
            "pnl": "-437.50",
            "return_pct": "-0.437500",
            "entry_reason": "MA 2 crossed above MA 3",
            "exit_reason": "MA 2 crossed below MA 3",
            "open": False,
        }
    ]
    stats = body["stats"]
    assert (stats["final_equity"], stats["total_return"], stats["buy_hold_return"]) == ("562.50", "-0.437500", "-0.550000")
    assert (stats["trades"], stats["wins"], stats["win_rate"], stats["costs"]) == (1, 0, "0.000000", "0.00")
    assert len(body["equity"]) == 9
    assert body["equity"][0] == {"t": "2026-07-01T04:00:00+00:00", "v": "1000.00", "hold": "1000.00"}
    assert body["equity"][-1]["hold"] == "450.00"


def test_uses_sensible_defaults():
    body = client_for([10] * 5).get("/api/backtest/AAPL").json()
    assert (body["range"], body["strategy"], body["settings"]) == ("1Y", "sma_cross", {"cash": "10000.00", "slippage_bps": "5"})
    assert body["trades"] == [] and body["stats"]["final_equity"] == "10000.00"


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("cash=abc", "must be numbers"),
        ("cash=0", "cash must be between 1"),
        ("cash=NaN", "cash must be between 1"),
        ("cash=1e-999999", "cash must be between 1"),
        ("slippage_bps=600", "slippage_bps must be between"),
        ("strategy=momentum", "is not a strategy"),
        ("fast=100", "shorter than slow"),
        ("range=2W", "not a chart range"),
    ],
)
def test_rejects_bad_requests(query, message):
    res = client_for([10] * 5).get(f"/api/backtest/AAPL?{query}")
    assert res.status_code == 422
    assert message in res.json()["detail"]


def test_test_feed_has_no_backtests():
    assert client_for([10], feed="test").get("/api/backtest/FAKEPACA").status_code == 404


def test_fill_prices_are_rounded_for_display():
    closes = [100.13, 99.07, 98.11, 97.03, 99.21, 102.17, 98.33, 95.01, 94.57]
    body = client_for(closes).get("/api/backtest/AAPL?fast=2&slow=3&slippage_bps=5").json()
    [trade] = body["trades"]
    assert (trade["entry_price"], trade["exit_price"]) == ("102.2211", "94.5227")


def test_settings_with_huge_exponents_stay_small():
    res = client_for([10] * 5).get("/api/backtest/AAPL?slippage_bps=1e-99999999")
    assert res.status_code == 200
    assert len(res.content) < 5000
    assert res.json()["settings"]["slippage_bps"] == "0"


def test_bad_prices_from_alpaca_are_a_bad_gateway():
    res = client_for([10, 0, 10, 10]).get("/api/backtest/AAPL")
    assert res.status_code == 502

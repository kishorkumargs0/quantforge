import asyncio
import time

import httpx
import pytest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from quantforge.api import MarketService, create_app
from quantforge.api.history import BarHistory
from quantforge.marketdata import AlpacaRest, CandleBuilder, DaySummary, MarketClock, MarketHub, MarketState, Quote, StreamStatus, Trade


def trade(symbol: str, price: str, at: datetime) -> Trade:
    return Trade(symbol, Decimal(price), 50, at, at)


def quote(symbol: str, bid: str, ask: str, at: datetime) -> Quote:
    return Quote(symbol, Decimal(bid), 3, Decimal(ask), 2, at, at)


class WaitingSource:
    def __init__(self, events):
        self.status = StreamStatus.LIVE
        self.hub = None
        self._events = events

    async def events(self):
        while self.hub.subscriber_count == 0:
            await asyncio.sleep(0.005)
        for event in self._events:
            yield event
        await asyncio.Event().wait()


def make_service(source=None) -> MarketService:
    source = source or WaitingSource([])
    hub = MarketHub(source, MarketState(stale_after=timedelta(seconds=15)))
    source.hub = hub
    service = MarketService(hub, feed="iex", symbols=["AAPL", "SPY"])
    service.days["AAPL"] = DaySummary("AAPL", Decimal("187.5"), Decimal("190.25"), Decimal("186.8"), Decimal("189.1"), 1200000, Decimal("187.3"))
    return service


def test_watchlist_view_uses_exact_decimal_math():
    service = make_service()
    now = datetime.now(timezone.utc)
    service.hub.publish(trade("AAPL", "189.12", now))
    service.hub.publish(quote("AAPL", "189.10", "189.13", now))

    body = TestClient(create_app(service)).get("/api/watchlist").json()
    aapl, spy = body["symbols"]

    assert aapl["last"] == "189.12"
    assert aapl["change"] == "1.82"
    assert aapl["change_pct"] == "0.97"
    assert aapl["spread"] == "0.03"
    assert (aapl["bid_size"], aapl["ask_size"], aapl["last_size"]) == (3, 2, 50)
    assert aapl["high"] == "190.25" and aapl["volume"] == 1200000
    assert aapl["stale"] is False

    assert spy["symbol"] == "SPY"
    assert spy["last"] is None and spy["change"] is None and spy["stale"] is True


def test_whole_dollar_prices_and_empty_quote_sides():
    service = make_service()
    now = datetime.now(timezone.utc)
    service.days["SPY"] = DaySummary("SPY", Decimal(598), Decimal(601), Decimal(597), Decimal(600), 5, Decimal(590))
    service.hub.publish(trade("SPY", "600", now))
    service.hub.publish(Quote("SPY", Decimal(600), 1, Decimal(0), 0, now, now))

    view = service.symbol_view("SPY", now)

    assert (view["change"], view["change_pct"]) == ("10", "1.69")
    assert (view["bid"], view["ask"], view["spread"]) == ("600", None, None)


def test_old_data_is_reported_stale():
    service = make_service()
    service.hub.publish(trade("AAPL", "189.12", datetime.now(timezone.utc) - timedelta(minutes=5)))
    view = service.symbol_view("AAPL", datetime.now(timezone.utc))
    assert view["last"] == "189.12" and view["stale"] is True


def test_status_reports_stream_feed_and_market_hours():
    service = make_service()
    tz = timezone(timedelta(hours=-5))
    service.clock = MarketClock(False, datetime(2026, 12, 16, 19, tzinfo=tz), datetime(2026, 12, 17, 9, 30, tzinfo=tz), datetime(2026, 12, 17, 16, tzinfo=tz))

    status = TestClient(create_app(service)).get("/api/status").json()

    assert status == {
        "stream": "live",
        "feed": "iex",
        "market_open": False,
        "next_open": "2026-12-17T09:30:00-05:00",
        "next_close": "2026-12-17T16:00:00-05:00",
    }


def test_websocket_sends_snapshot_then_live_updates_and_cleans_up():
    now = datetime.now(timezone.utc)
    service = make_service(WaitingSource([trade("AAPL", "189.12", now)]))

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(service.hub.run())
        yield
        task.cancel()

    app = create_app(service, push_interval=0.01, lifespan=lifespan)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/market") as ws:
            snapshot = ws.receive_json()
            assert snapshot["type"] == "snapshot"
            assert snapshot["status"]["stream"] == "live"
            assert [s["symbol"] for s in snapshot["symbols"]] == ["AAPL", "SPY"]
            assert snapshot["symbols"][0]["last"] is None

            update = ws.receive_json()
            assert update["type"] == "update"
            assert [(s["symbol"], s["last"], s["stale"]) for s in update["symbols"]] == [("AAPL", "189.12", False)]

        deadline = time.monotonic() + 2
        while service.hub.subscriber_count and time.monotonic() < deadline:
            time.sleep(0.01)
        assert service.hub.subscriber_count == 0


def test_view_includes_the_live_candle():
    service = make_service()
    service.candles = CandleBuilder()
    service.hub.add_listener(service.candles.apply)
    now = datetime(2026, 12, 17, 15, 0, 30, tzinfo=timezone.utc)
    service.hub.publish(trade("AAPL", "189.12", now))

    candle = service.symbol_view("AAPL", now)["candle"]

    assert candle == {"t": "2026-12-17T15:00:00+00:00", "o": "189.12", "h": "189.12", "l": "189.12", "c": "189.12", "v": 50}
    assert service.symbol_view("SPY", now)["candle"] is None


def history_returning(response: httpx.Response) -> BarHistory:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: response))
    return BarHistory(AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex"))


def test_bars_endpoint_returns_history():
    service = make_service()
    service.history = history_returning(httpx.Response(200, text='{"bars": [{"t": "2026-12-17T05:00:00Z", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 9}], "next_page_token": null}'))

    body = TestClient(create_app(service)).get("/api/bars/aapl?range=6M").json()

    assert (body["symbol"], body["range"], body["timeframe"]) == ("AAPL", "6M", "1Day")
    assert body["bars"][0]["c"] == "1.5"


def test_bars_endpoint_explains_failures():
    service = make_service()
    client = TestClient(create_app(service))
    assert client.get("/api/bars/AAPL").status_code == 503

    service.history = history_returning(httpx.Response(403, text='{"message": "forbidden"}'))
    res = client.get("/api/bars/AAPL")
    assert res.status_code == 502 and "403" in res.json()["detail"]

    assert client.get("/api/bars/AAPL?range=2W").status_code == 422


@pytest.mark.parametrize("body", ["<html>proxy error</html>", '{"bars": [{"t": "2026-12-17T05:00:00Z", "o": 1}]}', '{"bars": [{"t": "2026-12-17T05:00:00Z", "o": "x", "h": 1, "l": 1, "c": 1, "v": 1}]}'])
def test_unreadable_history_from_alpaca_is_a_bad_gateway(body):
    service = make_service()
    service.history = history_returning(httpx.Response(200, text=body))
    res = TestClient(create_app(service)).get("/api/bars/AAPL")
    assert res.status_code == 502
    assert "could not be read" in res.json()["detail"]


def test_test_feed_has_no_price_history():
    service = make_service()
    service.feed = "test"
    service.history = history_returning(httpx.Response(200, text='{"bars": []}'))
    res = TestClient(create_app(service)).get("/api/bars/FAKEPACA")
    assert res.status_code == 404


def test_cors_allows_the_dev_frontend():
    app = create_app(make_service(), cors_origins=["http://localhost:5173"])
    res = TestClient(app).get("/api/status", headers={"Origin": "http://localhost:5173"})
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"

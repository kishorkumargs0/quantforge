import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from quantforge.marketdata import AlpacaRest, Bar, Quote, Trade

SNAPSHOTS = """{
  "AAPL": {
    "latestTrade": {"t": "2026-12-15T20:59:59.123456789Z", "x": "V", "p": 189.12, "s": 100, "c": ["@"], "i": 1, "z": "C"},
    "latestQuote": {"t": "2026-12-15T20:59:59.5Z", "ax": "V", "ap": 189.13, "as": 2, "bx": "V", "bp": 189.1, "bs": 3, "c": ["R"], "z": "C"},
    "minuteBar": {"t": "2026-12-15T20:59:00Z", "o": 189.0, "h": 189.2, "l": 188.9, "c": 189.1, "v": 5000, "n": 40, "vw": 189.05},
    "dailyBar": {"t": "2026-12-15T05:00:00Z", "o": 187.5, "h": 190.25, "l": 186.8, "c": 189.1, "v": 1200000, "n": 9000, "vw": 188.7},
    "prevDailyBar": {"t": "2026-12-14T05:00:00Z", "o": 186.0, "h": 188.0, "l": 185.5, "c": 187.3, "v": 1100000, "n": 8500, "vw": 187.0}
  },
  "NEWCO": {"latestTrade": {"t": "2026-12-15T20:00:00Z", "x": "V", "p": 10.5, "s": 5, "c": [], "i": 2, "z": "C"}},
  "EMPTY": null
}"""

CLOCK = '{"timestamp": "2026-12-16T19:16:00.123456789-05:00", "is_open": false, "next_open": "2026-12-17T09:30:00-05:00", "next_close": "2026-12-17T16:00:00-05:00"}'


def make_rest(requests: list, feed: str = "iex") -> AlpacaRest:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = SNAPSHOTS if request.url.path == "/v2/stocks/snapshots" else CLOCK
        return httpx.Response(200, text=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AlpacaRest(client, "key-id", "secret", trading_url="https://paper-api.alpaca.markets/", feed=feed)


async def test_snapshots_return_exact_day_summaries_and_seed_events():
    requests = []
    days, events = await make_rest(requests).snapshots(["AAPL", "NEWCO", "EMPTY"])

    request = requests[0]
    assert request.url.host == "data.alpaca.markets"
    assert request.url.params["symbols"] == "AAPL,NEWCO,EMPTY"
    assert request.url.params["feed"] == "iex"
    assert request.headers["APCA-API-KEY-ID"] == "key-id"
    assert request.headers["APCA-API-SECRET-KEY"] == "secret"

    aapl = days["AAPL"]
    assert (aapl.open, aapl.high, aapl.low, aapl.prev_close) == (Decimal("187.5"), Decimal("190.25"), Decimal("186.8"), Decimal("187.3"))
    assert aapl.volume == 1200000
    assert days["NEWCO"].prev_close is None and days["NEWCO"].volume is None
    assert "EMPTY" not in days

    kinds = {(type(e), e.symbol) for e in events}
    assert kinds == {(Trade, "AAPL"), (Quote, "AAPL"), (Bar, "AAPL"), (Trade, "NEWCO")}
    trade = next(e for e in events if isinstance(e, Trade) and e.symbol == "AAPL")
    assert trade.price == Decimal("189.12")
    assert trade.timestamp.microsecond == 123456


async def test_whole_dollar_values_are_decimal_and_old_snapshots_read_as_old():
    body = '{"SPY": {"latestTrade": {"t": "2026-12-12T21:00:00Z", "p": 600, "s": 10}, "dailyBar": {"o": 598, "h": 601, "l": 597, "c": 600, "v": 5}, "prevDailyBar": {"c": 590}}}'
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    rest = AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex")

    days, events = await rest.snapshots(["SPY"])

    spy = days["SPY"]
    assert all(isinstance(v, Decimal) for v in (spy.open, spy.high, spy.low, spy.close, spy.prev_close))
    assert isinstance(events[0].price, Decimal)
    assert events[0].received_at == events[0].timestamp


async def test_empty_symbol_list_makes_no_request():
    requests = []
    assert await make_rest(requests).snapshots([]) == ({}, [])
    assert requests == []


async def test_clock_parses_offsets_and_nanoseconds():
    requests = []
    clock = await make_rest(requests).clock()
    assert requests[0].url == "https://paper-api.alpaca.markets/v2/clock"
    assert clock.is_open is False
    assert clock.timestamp.utcoffset() == timedelta(hours=-5)
    assert clock.timestamp.microsecond == 123456
    assert clock.next_open.astimezone(timezone.utc) == datetime(2026, 12, 17, 14, 30, tzinfo=timezone.utc)


async def test_http_errors_are_raised():
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403, text='{"message": "forbidden"}')))
    rest = AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex")
    with pytest.raises(httpx.HTTPStatusError):
        await rest.clock()

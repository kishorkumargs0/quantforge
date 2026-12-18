import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from quantforge.api.history import MARKET_TZ, BarHistory, ChartRequestError, history_start, last_sessions
from quantforge.marketdata import AlpacaRest

NOW = datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc)


def bar(t: str, close: float = 100.5) -> dict:
    return {"t": t, "o": 100, "h": 101, "l": 99.5, "c": close, "v": 1200, "n": 10, "vw": 100.2}


def make_history(pages: list[dict], requests: list, **kwargs) -> BarHistory:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=json.dumps(pages[len(requests) - 1]))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rest = AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex")
    return BarHistory(rest, **kwargs)


async def test_follows_page_tokens_and_formats_bars():
    pages = [
        {"bars": [bar("2026-11-18T05:00:00Z")], "symbol": "AAPL", "next_page_token": "abc"},
        {"bars": [bar("2026-11-19T05:00:00Z", 101)], "symbol": "AAPL", "next_page_token": None},
    ]
    requests = []
    payload = await make_history(pages, requests).get("AAPL", "1M", NOW)

    assert requests[0].url.path == "/v2/stocks/AAPL/bars"
    params = requests[0].url.params
    assert (params["timeframe"], params["feed"], params["adjustment"]) == ("1Hour", "iex", "split")
    assert params["start"] == "2026-11-16T05:00:00Z"
    assert "page_token" not in params
    assert requests[1].url.params["page_token"] == "abc"

    assert payload["timeframe"] == "1Hour"
    assert payload["bars"] == [
        {"t": "2026-11-18T05:00:00+00:00", "o": "100", "h": "101", "l": "99.5", "c": "100.5", "v": 1200},
        {"t": "2026-11-19T05:00:00+00:00", "o": "100", "h": "101", "l": "99.5", "c": "101", "v": 1200},
    ]


async def test_one_day_range_keeps_only_the_latest_session():
    pages = [{"bars": [bar("2026-12-16T20:59:00Z"), bar("2026-12-17T14:30:00Z"), bar("2026-12-17T20:59:00Z")], "next_page_token": None}]
    payload = await make_history(pages, []).get("AAPL", "1D", NOW)
    assert [b["t"] for b in payload["bars"]] == ["2026-12-17T14:30:00+00:00", "2026-12-17T20:59:00+00:00"]


def test_sessions_are_split_by_new_york_date_not_utc():
    from quantforge.marketdata.events import parse_event

    late = parse_event({**bar("2026-12-17T01:30:00Z"), "T": "b", "S": "AAPL"}, NOW)
    next_day = parse_event({**bar("2026-12-17T14:30:00Z"), "T": "b", "S": "AAPL"}, NOW)
    assert last_sessions([late, next_day], 1) == [next_day]


async def test_empty_history_is_an_empty_list():
    payload = await make_history([{"bars": None, "next_page_token": None}], []).get("AAPL", "6M", NOW)
    assert payload["bars"] == []


async def test_responses_are_cached_until_the_ttl_passes():
    now = [0.0]
    requests = []
    pages = [{"bars": [bar("2026-12-17T14:30:00Z")], "next_page_token": None}] * 2
    history = make_history(pages, requests, ttl=30, clock=lambda: now[0])

    await history.get("AAPL", "1D", NOW)
    await history.get("AAPL", "1D", NOW)
    assert len(requests) == 1

    now[0] = 31
    await history.get("AAPL", "1D", NOW)
    assert len(requests) == 2


@pytest.mark.parametrize(("symbol", "range_name"), [("aapl", "1D"), ("AAPL; DROP", "1D"), ("AAPL", "2W")])
async def test_rejects_bad_symbols_and_ranges(symbol, range_name):
    with pytest.raises(ChartRequestError):
        await make_history([], []).get(symbol, range_name, NOW)


def test_history_starts_at_midnight_in_new_york_so_holidays_cannot_cut_a_session():
    tuesday_after_new_year = datetime(2023, 1, 3, 8, 0, tzinfo=timezone.utc)
    start = history_start(tuesday_after_new_year, 14)
    assert start == datetime(2022, 12, 20, 0, 0, tzinfo=MARKET_TZ)
    weekdays = sum(1 for d in range(14) if (start + timedelta(days=d)).weekday() < 5)
    holidays = 2
    assert weekdays - holidays >= 5


async def test_concurrent_requests_share_one_upstream_call():
    requests = []
    pages = [{"bars": [bar("2026-12-17T14:30:00Z")], "next_page_token": None}] * 10
    history = make_history(pages, requests)

    results = await asyncio.gather(*(history.get("AAPL", "1D", NOW) for _ in range(10)))

    assert len(requests) == 1
    assert all(r == results[0] for r in results)


async def test_a_failed_load_is_retried_on_the_next_request():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(500, text="{}")
        return httpx.Response(200, text=json.dumps({"bars": [bar("2026-12-17T14:30:00Z")], "next_page_token": None}))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    history = BarHistory(AlpacaRest(client, "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex"))

    with pytest.raises(httpx.HTTPStatusError):
        await history.get("AAPL", "1D", NOW)
    assert len((await history.get("AAPL", "1D", NOW))["bars"]) == 1

import json
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from quantforge.marketdata import AlpacaRest
from quantforge.portfolio import AlpacaPortfolio, parse_account

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)

ACCOUNT = {
    "status": "ACTIVE",
    "currency": "USD",
    "cash": "61250.4",
    "equity": "100510.25",
    "last_equity": "100000",
    "buying_power": "201020.5",
    "trading_blocked": False,
    "account_blocked": False,
}
POSITIONS = [
    {"symbol": "AAPL", "qty": "40", "market_value": "7564.8", "avg_entry_price": "185.1", "unrealized_pl": "160.8", "side": "long"},
    {"symbol": "MSFT", "qty": "70", "market_value": "31695.05", "avg_entry_price": "450", "unrealized_pl": "195.05", "side": "long"},
]


def test_parses_an_alpaca_account_and_positions():
    snapshot = parse_account(ACCOUNT, POSITIONS, NOW)
    assert (snapshot.equity, snapshot.cash, snapshot.last_equity) == (Decimal("100510.25"), Decimal("61250.4"), Decimal("100000"))
    assert snapshot.trading_blocked is False
    assert snapshot.positions["AAPL"].qty == Decimal("40")
    assert snapshot.exposure == Decimal("39259.85")
    assert snapshot.day_change == Decimal("510.25")
    assert snapshot.day_change_pct == Decimal("0.0051025")
    assert snapshot.held("NVDA") is None


@pytest.mark.parametrize("change", [{"trading_blocked": True}, {"account_blocked": True}, {"status": "ACCOUNT_CLOSED"}])
def test_blocked_accounts_are_flagged(change):
    assert parse_account({**ACCOUNT, **change}, [], NOW).trading_blocked


def test_an_account_without_positions_has_no_exposure():
    snapshot = parse_account(ACCOUNT, [], NOW)
    assert (snapshot.exposure, snapshot.exposure_pct) == (Decimal(0), Decimal(0))


@pytest.mark.parametrize(
    "change",
    [{"last_equity": None}, {"equity": None}, {"cash": None}, {"equity": "NaN"}, {"last_equity": "0"}, {"equity": "-5"}, {"cash": "Infinity"}],
)
def test_incomplete_account_data_is_refused_instead_of_guessed(change):
    with pytest.raises(ValueError):
        parse_account({**ACCOUNT, **change}, [], NOW)


def test_unreadable_positions_are_refused():
    with pytest.raises(ValueError):
        parse_account(ACCOUNT, [{**POSITIONS[0], "market_value": "NaN"}], NOW)


async def test_reads_the_account_and_positions_from_the_trading_api():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path, request.headers["APCA-API-KEY-ID"]))
        return httpx.Response(200, text=json.dumps(ACCOUNT if request.url.path == "/v2/account" else POSITIONS))

    rest = AlpacaRest(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "key", "secret", trading_url="https://paper-api.alpaca.markets", feed="iex")
    snapshot = await AlpacaPortfolio(rest).snapshot(NOW)

    assert seen == [("paper-api.alpaca.markets", "/v2/account", "key"), ("paper-api.alpaca.markets", "/v2/positions", "key")]
    assert set(snapshot.positions) == {"AAPL", "MSFT"} and snapshot.fetched_at == NOW


async def test_the_snapshot_is_dated_from_before_the_first_request():
    answered = []

    def handler(request: httpx.Request) -> httpx.Response:
        answered.append(datetime.now(timezone.utc))
        return httpx.Response(200, text=json.dumps(ACCOUNT if request.url.path == "/v2/account" else POSITIONS))

    rest = AlpacaRest(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "key", "secret", trading_url="https://paper-api.alpaca.markets", feed="iex")
    snapshot = await AlpacaPortfolio(rest).snapshot()
    assert snapshot.fetched_at <= answered[0]

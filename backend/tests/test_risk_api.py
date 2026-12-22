import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from quantforge.api.app import create_app
from quantforge.api.risk import refresh_account
from quantforge.api.service import MarketService
from quantforge.config import Settings
from quantforge.marketdata import MarketHub, MarketState, ReplaySource, Trade
from quantforge.portfolio import AccountSnapshot, Position
from quantforge.risk import RiskLimits

D = Decimal


def make_service() -> MarketService:
    hub = MarketHub(ReplaySource([]), MarketState(stale_after=timedelta(seconds=15)))
    return MarketService(hub, feed="iex", symbols=["AAPL", "NVDA"])


def snapshot(fetched_at: datetime, **held) -> AccountSnapshot:
    positions = {s: Position(s, D(v) / 100, D(v), D("100"), D(0)) for s, v in held.items()}
    return AccountSnapshot(D("100000"), D("50000"), D("99000"), False, fetched_at, positions)


def test_reports_limits_and_waits_for_the_account():
    body = TestClient(create_app(make_service())).get("/api/risk").json()

    assert body["mode"] == "paper"
    assert body["emergency_stop"] == {"active": False, "since": None}
    assert body["limits"] == {
        "max_order_value": "5000.00",
        "max_position_pct": "0.100000",
        "max_exposure_pct": "0.500000",
        "daily_loss_pct": "0.020000",
        "max_positions": 5,
    }
    assert body["account"] is None
    assert [b["reason"] for b in body["buy_blocks"]] == ["no_account"]
    assert body["max_buy"] == {"AAPL": None, "NVDA": None}


def test_shows_the_account_and_the_largest_buy_per_symbol():
    service = make_service()
    now = datetime.now(timezone.utc)
    service.account = snapshot(now, AAPL="8000")
    service.hub.publish(Trade("AAPL", D("200"), 10, now, now))
    service.hub.publish(Trade("NVDA", D("130.5"), 10, now, now))

    body = TestClient(create_app(service)).get("/api/risk").json()

    assert body["account"]["equity"] == "100000.00"
    assert (body["account"]["day_change"], body["account"]["day_change_pct"]) == ("1000.00", "0.010101")
    assert (body["account"]["exposure"], body["account"]["exposure_pct"], body["account"]["positions"]) == ("8000.00", "0.080000", 1)
    assert body["buy_blocks"] == []
    assert body["max_buy"]["AAPL"] == {"shares": 10, "price": "200", "value": "2000.00"}
    assert body["max_buy"]["NVDA"] == {"shares": 38, "price": "130.5", "value": "4959.00"}


def test_an_old_account_or_stale_price_counts_as_unknown():
    service = make_service()
    now = datetime.now(timezone.utc)
    service.account = snapshot(now - timedelta(minutes=2))
    service.hub.publish(Trade("AAPL", D("200"), 10, now - timedelta(minutes=5), now - timedelta(minutes=5)))

    body = TestClient(create_app(service)).get("/api/risk").json()

    assert body["account"] is None
    assert body["max_buy"]["AAPL"] is None


def test_emergency_stop_turns_on_and_off():
    service = make_service()
    now = datetime.now(timezone.utc)
    service.account = snapshot(now)
    service.hub.publish(Trade("AAPL", D("200"), 10, now, now))
    client = TestClient(create_app(service))

    on = client.post("/api/risk/emergency-stop", json={"active": True}).json()
    assert on["emergency_stop"]["active"] is True and on["emergency_stop"]["since"]
    assert [b["reason"] for b in on["buy_blocks"]] == ["emergency_stop"]
    assert on["max_buy"]["AAPL"]["shares"] == 0

    off = client.post("/api/risk/emergency-stop", json={"active": False}).json()
    assert off["emergency_stop"] == {"active": False, "since": None}
    assert off["max_buy"]["AAPL"]["shares"] == 25

    assert client.post("/api/risk/emergency-stop", json={"active": "maybe"}).status_code == 422
    assert client.post("/api/risk/emergency-stop", json={}).status_code == 422


class FlakyPortfolio:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)

    async def snapshot(self):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


async def test_account_refresh_records_failures_and_recovers():
    service = make_service()
    request = httpx.Request("GET", "https://paper-api.alpaca.markets/v2/account")
    good = snapshot(datetime.now(timezone.utc))
    portfolio = FlakyPortfolio(
        [httpx.HTTPStatusError("no", request=request, response=httpx.Response(403, request=request)), KeyError("equity"), AttributeError("list"), good]
    )

    task = asyncio.create_task(refresh_account(service, portfolio, 0))
    seen = []
    for _ in range(4):
        await asyncio.sleep(0)
        seen.append(service.account_error)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert seen == [
        "Alpaca returned 403 for the account.",
        "Alpaca sent account data that could not be read.",
        "Alpaca sent account data that could not be read.",
        None,
    ]
    assert service.account is good


def test_settings_carry_the_trading_mode_and_risk_limits():
    paper = Settings(apca_api_key_id="k", apca_api_secret_key="s", _env_file=None)
    live = Settings(apca_api_key_id="k", apca_api_secret_key="s", apca_api_base_url="https://api.alpaca.markets", risk_max_positions=3, _env_file=None)
    assert (paper.trading_mode, live.trading_mode) == ("paper", "live")
    for url in ("https://api.alpaca.markets/paper", "http://paper-api.alpaca.markets", "https://paper-api.alpaca.markets.evil.com", "https://example.com"):
        with pytest.raises(ValueError):
            Settings(apca_api_key_id="k", apca_api_secret_key="s", apca_api_base_url=url, _env_file=None).trading_mode
    assert Settings(apca_api_key_id="k", apca_api_secret_key="s", apca_api_base_url="https://paper-api.alpaca.markets/", _env_file=None).trading_mode == "paper"
    assert RiskLimits.from_settings(paper) == RiskLimits()
    assert RiskLimits.from_settings(live).max_positions == 3

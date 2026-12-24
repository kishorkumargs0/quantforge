import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from quantforge.api.app import create_app
from quantforge.api import robot as robot_api
from quantforge.api.robot import keep_orders_current, market_is_open
from quantforge.api.service import MarketService
from quantforge.marketdata import MarketClock, MarketHub, MarketState, ReplaySource
from quantforge.orders import OrderManager, OrderState, TrackedOrder
from quantforge.portfolio import AccountSnapshot
from quantforge.risk import RiskEngine
from quantforge.robot import Robot
from quantforge.strategy import Side

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)


class QuietBroker:
    def __init__(self):
        self.config_reads = 0
        self.safe = True
        self.open = []

    async def account_config(self):
        self.config_reads += 1
        return {"no_shorting": self.safe, "max_margin_multiplier": "1"}

    async def open_orders(self):
        if isinstance(self.open, Exception):
            raise self.open
        return self.open

    async def fetch(self, client_id):
        return {"status": "filled", "filled_qty": "3", "filled_avg_price": "101.5", "filled_at": NOW.isoformat()}


async def no_history(symbol, now):
    return []


def make_service(with_robot=True):
    hub = MarketHub(ReplaySource([]), MarketState(stale_after=timedelta(seconds=15)))
    service = MarketService(hub, feed="iex", symbols=["NVDA"])
    service.orders = OrderManager(QuietBroker(), RiskEngine(), clock=lambda: NOW)
    if with_robot:
        service.robot = Robot(
            orders=service.orders,
            symbols=["NVDA"],
            strategy_name="sma_cross",
            account=lambda: AccountSnapshot(Decimal("100000"), Decimal("50000"), Decimal("100000"), False, NOW),
            is_stale=lambda s, n: False,
            last_price=lambda s: None,
            market_open=lambda: True,
            history=no_history,
            clock=lambda: NOW,
        )
        service.robot_unavailable = None
    return service


def test_reports_a_missing_robot_and_refuses_to_switch_it():
    service = make_service(with_robot=False)
    service.robot_unavailable = "The robot doesn't run on the test feed."
    client = TestClient(create_app(service))

    body = client.get("/api/robot").json()
    assert (body["available"], body["enabled"], body["unavailable_reason"]) == (False, False, "The robot doesn't run on the test feed.")
    res = client.post("/api/robot", json={"enabled": True})
    assert res.status_code == 409 and res.json()["detail"] == "The robot doesn't run on the test feed."


def test_reports_the_account_check_and_recent_orders():
    service = make_service()
    order = TrackedOrder("qf-1", "NVDA", Side.BUY, 3, Decimal("101.2"), "MA 20 crossed above MA 50", NOW, state=OrderState.OPEN)
    service.orders.orders[order.client_id] = order

    body = TestClient(create_app(service)).get("/api/robot").json()

    assert body["strategy"] == {"name": "sma_cross", "title": "MA crossover"}
    assert body["symbols"] == ["NVDA"]
    assert [b["reason"] for b in body["blocks"]] == ["unsafe_account", "orders_not_loaded"]
    assert body["orders"] == [
        {
            "id": "qf-1",
            "symbol": "NVDA",
            "side": "buy",
            "qty": 3,
            "state": "open",
            "reference_price": "101.2",
            "filled_qty": 0,
            "filled_avg_price": None,
            "reason": "MA 20 crossed above MA 50",
            "error": None,
            "created_at": NOW.isoformat(),
            "updated_at": None,
        }
    ]


def test_turns_the_robot_on_and_off():
    service = make_service()
    with TestClient(create_app(service)) as client:
        assert client.post("/api/robot", json={"enabled": True, "strategy": "zscore"}).json()["warming"] is True
        body = client.get("/api/robot").json()
        assert body["enabled"] is True and body["strategy"]["name"] == "zscore"
        assert body["activity"][0]["message"] == "Robot on: Mean reversion on NVDA."

        off = client.post("/api/robot", json={"enabled": False}).json()
        assert off["enabled"] is False
        assert off["activity"][0]["message"] == "Robot turned off from the app."

        assert client.post("/api/robot", json={"enabled": True, "strategy": "momentum"}).status_code == 422
        assert client.post("/api/robot", json={"enabled": "yes please"}).status_code == 422


async def test_upkeep_confirms_the_account_and_updates_orders():
    service = make_service()
    order = TrackedOrder("qf-1", "NVDA", Side.BUY, 3, Decimal("101.2"), "test", NOW, state=OrderState.OPEN)
    service.orders.orders[order.client_id] = order

    task = asyncio.create_task(keep_orders_current(service.orders, 0, apply_safe_config=False))
    for _ in range(3):
        await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert service.orders.safe_account is True
    assert (order.state, order.filled_qty, order.filled_avg_price) == (OrderState.FILLED, 3, Decimal("101.5"))


async def run_upkeep(service, rounds=3):
    task = asyncio.create_task(keep_orders_current(service.orders, 0, apply_safe_config=False))
    for _ in range(rounds):
        await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_upkeep_keeps_retrying_the_open_orders_and_still_updates_the_rest():
    service = make_service()
    broker = service.orders.broker
    broker.open = ValueError("not json")
    order = TrackedOrder("qf-1", "NVDA", Side.BUY, 3, Decimal("101.2"), "test", NOW, state=OrderState.OPEN)
    service.orders.orders[order.client_id] = order
    await run_upkeep(service)
    assert order.state is OrderState.FILLED and service.orders.open_orders_loaded is False
    broker.open = []
    await run_upkeep(service)
    assert service.orders.open_orders_loaded is True and service.orders.gate() == []


async def test_upkeep_notices_when_the_account_stops_being_safe(monkeypatch):
    service = make_service()
    await run_upkeep(service)
    assert service.orders.safe_account is True and service.orders.broker.config_reads == 1

    monkeypatch.setattr(robot_api, "ACCOUNT_CHECK_SECONDS", 0)
    service.orders.broker.safe = False
    await run_upkeep(service)
    assert [r.reason.value for r in service.orders.gate()] == ["unsafe_account"]


def test_the_market_counts_as_closed_just_before_the_bell():
    close = NOW + timedelta(hours=3)
    clock = MarketClock(is_open=True, timestamp=NOW, next_open=NOW + timedelta(days=1), next_close=close)
    assert market_is_open(clock, close - timedelta(seconds=30)) is True
    assert market_is_open(clock, close - timedelta(seconds=10)) is False
    assert market_is_open(clock, close + timedelta(seconds=1)) is False
    assert market_is_open(None, NOW) is None

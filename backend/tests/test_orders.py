import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from quantforge.marketdata import AlpacaRest
from quantforge.orders import AlpacaBroker, OrderManager, OrderState, is_safe_config
from quantforge.portfolio import AccountSnapshot, Position
from quantforge.risk import OrderRequest, Pending, RejectReason, RiskEngine
from quantforge.strategy import Side

T0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
D = Decimal


class FakeAlpaca:
    def __init__(self):
        self.requests: list[tuple[str, str, dict | None]] = []
        self.orders: dict[str, dict] = {}
        self.config = {"no_shorting": False, "max_margin_multiplier": "2"}
        self.fail_submit: int | None = None
        self.drop_submit = False
        self.lose_reply: httpx.Response | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        path = request.url.path
        if path == "/v2/account/configurations":
            if request.method == "PATCH":
                self.config.update(body)
            return httpx.Response(200, json=self.config)
        if path == "/v2/orders" and request.method == "POST":
            if self.fail_submit:
                return httpx.Response(self.fail_submit, json={"message": "insufficient qty available for order"})
            order = {**body, "id": f"broker-{len(self.orders)}", "status": "accepted", "filled_qty": "0", "created_at": T0.isoformat()}
            self.orders[body["client_order_id"]] = order
            if self.drop_submit:
                raise httpx.ReadTimeout("dropped", request=request)
            if self.lose_reply is not None:
                return self.lose_reply
            return httpx.Response(200, json=order)
        if path == "/v2/orders" and request.method == "GET":
            return httpx.Response(200, json=[o for o in self.orders.values() if o["status"] in ("accepted", "new")])
        if path == "/v2/orders:by_client_order_id":
            order = self.orders.get(request.url.params["client_order_id"])
            return httpx.Response(200, json=order) if order else httpx.Response(404, json={"message": "order not found"})
        return httpx.Response(404)

    def fill(self, client_id: str, price: str, at: datetime):
        order = self.orders[client_id]
        order.update(status="filled", filled_qty=order["qty"], filled_avg_price=price, filled_at=at.isoformat(), updated_at=at.isoformat())


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def make(mode="paper", allow_live=False):
    fake = FakeAlpaca()
    rest = AlpacaRest(httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)), "k", "s", trading_url="https://paper-api.alpaca.markets", feed="iex")
    clock = Clock()
    manager = OrderManager(AlpacaBroker(rest), RiskEngine(), mode=mode, allow_live=allow_live, clock=clock)
    manager.safe_account = True
    manager.account_problem = None
    manager.open_orders_loaded = True
    return fake, manager, clock


def account(at=T0, cash="50000", **held):
    positions = {s: Position(s, D(q), D(q) * 100, D("100"), D(0)) for s, q in held.items()}
    return AccountSnapshot(D("100000"), D(cash), D("100000"), False, at, positions)


def buy(symbol, qty, price="100"):
    return OrderRequest(symbol, Side.BUY, qty, D(price))


async def test_sends_an_approved_market_order_with_its_own_id():
    fake, manager, _ = make()
    order, decision = await manager.place(buy("nvda", 10), account(), stale=False, reason="MA 20 crossed above MA 50")

    assert decision.approved and order.state is OrderState.OPEN
    method, path, body = fake.requests[-1]
    assert (method, path) == ("POST", "/v2/orders")
    assert body == {"symbol": "NVDA", "qty": "10", "side": "buy", "type": "market", "time_in_force": "day", "client_order_id": order.client_id}
    assert order.client_id.startswith("qf-") and order.broker_id == "broker-0"
    assert order.reason == "MA 20 crossed above MA 50"


async def test_a_rejected_check_never_reaches_alpaca():
    fake, manager, _ = make()
    order, decision = await manager.place(buy("NVDA", 60), account(), stale=False, reason="test")
    assert order is None and [r.reason for r in decision.rejections] == [RejectReason.MAX_ORDER_VALUE]
    assert fake.requests == []


async def test_open_orders_hold_back_cash_until_the_account_shows_the_fill():
    fake, manager, clock = make()
    first, _ = await manager.place(buy("NVDA", 45), account(cash="9000"), stale=False, reason="a")
    _, second = await manager.place(buy("AAPL", 46), account(cash="9000"), stale=False, reason="b")
    assert [r.reason for r in second.rejections] == [RejectReason.INSUFFICIENT_CASH]

    clock.now = T0 + timedelta(seconds=5)
    fake.fill(first.client_id, "100", clock.now)
    await manager.sync()
    assert first.state is OrderState.FILLED
    assert manager.pending(account(at=T0 + timedelta(seconds=4), cash="9000")).buy_value == {"NVDA": D("4500")}
    assert manager.pending(account(at=T0 + timedelta(seconds=6), cash="4500", NVDA="45")).buy_value == {}


async def test_open_orders_count_toward_the_position_limit():
    _, manager, _ = make()
    snapshot = account(AAPL="1", MSFT="1", AMD="1", TSLA="1")
    first, _ = await manager.place(buy("NVDA", 1), snapshot, stale=False, reason="a")
    _, second = await manager.place(buy("QQQ", 1), snapshot, stale=False, reason="b")
    assert first is not None
    assert [r.reason for r in second.rejections] == [RejectReason.MAX_POSITIONS]


async def test_open_sells_cannot_sell_the_same_shares_twice():
    _, manager, _ = make()
    snapshot = account(NVDA="10")
    sell = OrderRequest("NVDA", Side.SELL, 10, D("100"))
    first, _ = await manager.place(sell, snapshot, stale=False, reason="a")
    _, again = await manager.place(sell, snapshot, stale=False, reason="b")
    assert first is not None
    assert [r.reason for r in again.rejections] == [RejectReason.NOT_HELD]


async def test_alpaca_refusing_an_order_is_recorded_with_its_message():
    fake, manager, _ = make()
    fake.fail_submit = 403
    order, decision = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert decision.approved and order.state is OrderState.REJECTED
    assert order.error == "Alpaca refused the order (403): insufficient qty available for order"
    assert manager.pending(account()).buy_value == {}


async def test_a_lost_reply_is_resolved_by_looking_the_order_up():
    fake, manager, clock = make()
    fake.drop_submit = True
    order, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert order.state is OrderState.UNKNOWN
    assert manager.pending(account()).buy_value == {"NVDA": D("100")}

    await manager.sync()
    assert order.state is OrderState.OPEN and order.error is None


@pytest.mark.parametrize("reply", [httpx.Response(504), httpx.Response(408), httpx.Response(200, text="<html>"), httpx.Response(200, json={"status": "new", "filled_qty": "NaN"})])
async def test_an_unclear_reply_keeps_the_money_reserved_until_the_order_is_found(reply):
    fake, manager, _ = make()
    fake.lose_reply = reply
    order, _ = await manager.place(buy("NVDA", 45), account(cash="9000"), stale=False, reason="a")
    assert order.state is OrderState.UNKNOWN

    again, decision = await manager.place(buy("NVDA", 46), account(cash="9000"), stale=False, reason="b")
    assert again is None and RejectReason.INSUFFICIENT_CASH in [r.reason for r in decision.rejections]
    assert len(fake.orders) == 1

    await manager.sync()
    assert order.state is OrderState.OPEN and order.error is None


async def test_one_unreadable_order_does_not_stop_the_others_from_updating():
    fake, manager, _ = make()
    bad, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    good, _ = await manager.place(buy("AAPL", 1), account(), stale=False, reason="b")
    fake.orders[bad.client_id]["filled_qty"] = "abc"
    fake.fill(good.client_id, "100", T0)
    await manager.sync()
    assert bad.state is OrderState.OPEN and good.state is OrderState.FILLED


async def test_a_fill_stays_reserved_even_if_the_local_clock_runs_ahead_of_alpaca():
    fake, manager, clock = make()
    order, _ = await manager.place(buy("NVDA", 10), account(), stale=False, reason="a")
    fake.fill(order.client_id, "100", T0 - timedelta(seconds=20))
    clock.now = T0 + timedelta(seconds=5)
    await manager.sync()
    assert manager.pending(account(at=T0 + timedelta(seconds=3))).buy_value == {"NVDA": D("1000")}


async def test_an_order_that_never_arrived_is_given_up_after_two_minutes():
    fake, manager, clock = make()
    fake.drop_submit = True
    order, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    fake.orders.clear()

    await manager.sync()
    assert order.state is OrderState.UNKNOWN
    clock.now = T0 + timedelta(minutes=3)
    await manager.sync()
    assert order.state is OrderState.FAILED and order.error == "The order never reached Alpaca."


async def test_no_orders_until_the_account_is_safe_and_never_on_live_by_default():
    _, manager, _ = make()
    manager.safe_account = None
    manager.account_problem = "Checking the account settings at Alpaca."
    _, decision = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert [r.reason for r in decision.rejections] == [RejectReason.UNSAFE_ACCOUNT]

    _, live, _ = make(mode="live")
    _, decision = await live.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert [r.reason for r in decision.rejections] == [RejectReason.LIVE_NOT_ALLOWED]


async def test_makes_the_account_safe_when_allowed():
    fake, manager, _ = make()
    manager.safe_account = None
    assert await manager.check_account(apply=False) is False
    assert "no shorting" in manager.account_problem
    assert all(method == "GET" for method, _, _ in fake.requests)

    assert await manager.check_account(apply=True) is True
    assert ("PATCH", "/v2/account/configurations", {"no_shorting": True, "max_margin_multiplier": "1"}) in fake.requests
    assert manager.account_problem is None


async def test_open_orders_at_alpaca_are_picked_up_at_startup():
    fake, manager, _ = make()
    fake.orders["manual-1"] = {
        "id": "x1", "client_order_id": "manual-1", "symbol": "AAPL", "side": "buy", "qty": "5", "status": "new",
        "filled_qty": "0", "limit_price": "180", "created_at": T0.isoformat(),
    }
    assert await manager.load_open_orders() == 1
    assert manager.pending(account()).buy_value == {"AAPL": D("900")}


@pytest.mark.parametrize(
    ("config", "safe"),
    [({"no_shorting": True, "max_margin_multiplier": "1"}, True), ({"no_shorting": True, "max_margin_multiplier": "2"}, False), ({"no_shorting": False, "max_margin_multiplier": "1"}, False), ({}, False)],
)
def test_safe_config_needs_no_shorting_and_no_margin(config, safe):
    assert is_safe_config(config) is safe


async def test_nothing_goes_out_until_the_open_orders_have_loaded():
    fake, manager, _ = make()
    manager.open_orders_loaded = False
    _, decision = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert [r.reason for r in decision.rejections] == [RejectReason.ORDERS_NOT_LOADED]
    await manager.load_open_orders()
    order, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    assert order.state is OrderState.OPEN


def outside_order(**fields):
    return {"id": "x1", "client_order_id": "manual-1", "symbol": "NVDA", "side": "buy", "qty": "45", "status": "new", "filled_qty": "0", "limit_price": None, **fields}


@pytest.mark.parametrize("fields", [{}, {"qty": None, "notional": "4500"}])
async def test_new_buys_wait_for_an_open_buy_with_no_known_cost(fields):
    fake, manager, clock = make()
    fake.orders["manual-1"] = outside_order(**fields)
    await manager.load_open_orders()
    _, decision = await manager.place(buy("AAPL", 1), account(NVDA="5"), stale=False, reason="a")
    assert [r.reason for r in decision.rejections] == [RejectReason.UNPRICED_ORDER]
    sell, _ = await manager.place(OrderRequest("NVDA", Side.SELL, 5, D("100")), account(NVDA="5"), stale=False, reason="a")
    assert sell is not None

    fake.orders["manual-1"].update(status="filled", filled_qty="45", filled_avg_price="100")
    await manager.sync()
    order, _ = await manager.place(buy("AAPL", 1), account(), stale=False, reason="a")
    assert order is not None


async def test_an_open_stop_order_reserves_its_stop_price():
    fake, manager, _ = make()
    fake.orders["manual-1"] = outside_order(stop_price="100")
    await manager.load_open_orders()
    assert manager.pending(account()).buy_value == {"NVDA": D("4500")}


async def test_an_order_given_up_on_comes_back_if_alpaca_has_it():
    fake, manager, clock = make()
    fake.drop_submit = True
    order, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    arrived = dict(fake.orders)
    fake.orders.clear()
    clock.now = T0 + timedelta(minutes=3)
    await manager.sync()
    assert order.state is OrderState.FAILED
    fake.orders.update(arrived)
    assert await manager.load_open_orders() == 0
    assert order.state is OrderState.OPEN and manager.pending(account()).buy_value == {"NVDA": D("100")}


async def test_open_sells_alpaca_already_counted_are_not_subtracted_twice():
    fake, manager, clock = make()
    fake.orders["manual-1"] = outside_order(side="sell", qty="5", limit_price="200")
    await manager.load_open_orders()

    def held(at):
        return AccountSnapshot(D("100000"), D("50000"), D("100000"), False, at, {"NVDA": Position("NVDA", D("10"), D("1000"), D("100"), D(0), D("5"))})

    assert manager.pending(held(T0)).sell_qty == {"NVDA": 5}
    assert manager.pending(held(T0 + timedelta(seconds=1))).sell_qty == {}
    assert manager.pending(account(at=T0 + timedelta(seconds=1), NVDA="10")).sell_qty == {"NVDA": 5}


async def test_a_suspended_order_is_still_open():
    fake, manager, _ = make()
    order, _ = await manager.place(buy("NVDA", 1), account(), stale=False, reason="a")
    fake.orders[order.client_id]["status"] = "suspended"
    await manager.sync()
    assert order.state is OrderState.OPEN


def test_sells_use_the_shares_that_are_free_to_sell():
    engine = RiskEngine()
    snapshot = AccountSnapshot(D("100000"), D("50000"), D("100000"), False, T0, {"NVDA": Position("NVDA", D("10"), D("1000"), D("100"), D(0), D("4"))})
    assert engine.check(OrderRequest("NVDA", Side.SELL, 4, D("100")), snapshot, stale=False).approved
    assert not engine.check(OrderRequest("NVDA", Side.SELL, 5, D("100")), snapshot, stale=False).approved
    assert not engine.check(OrderRequest("NVDA", Side.SELL, 3, D("100")), snapshot, stale=False, pending=Pending(sell_qty={"NVDA": 2})).approved

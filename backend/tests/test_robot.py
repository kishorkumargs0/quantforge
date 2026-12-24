import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from quantforge.marketdata import Bar
from quantforge.orders import OrderManager
from quantforge.portfolio import AccountSnapshot, Position
from quantforge.risk import RiskEngine
from quantforge.robot import Robot
from quantforge.strategy import StrategyError

T0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
D = Decimal


class FakeBroker:
    def __init__(self):
        self.sent = []

    async def submit(self, order):
        self.sent.append((order.side.value, order.symbol, order.qty))
        return {"id": f"b{len(self.sent)}", "status": "accepted", "filled_qty": "0"}

    async def fetch(self, client_id):
        raise httpx.ConnectError("offline")


class World:
    def __init__(self, **held):
        self.now = T0 + timedelta(minutes=10, seconds=5)
        self.open = True
        self.prices = {"NVDA": D("101")}
        self.stale = False
        self.history_error = None
        self.snapshot = AccountSnapshot(D("100000"), D("50000"), D("100000"), False, self.now, {s: Position(s, D(q), D(q) * 100, D("100"), D(0)) for s, q in held.items()})

    async def history(self, symbol, now):
        if self.history_error:
            raise self.history_error
        return [bar(symbol, 10, i) for i in range(5)] + [bar(symbol, 9, 5)]


def bar(symbol, close, minute):
    price = D(str(close))
    at = T0 + timedelta(minutes=minute)
    return Bar(symbol, price, price, price, price, 100, at, at)


def make(world, **kwargs):
    broker = FakeBroker()
    orders = OrderManager(broker, RiskEngine(), clock=lambda: world.now)
    orders.safe_account = True
    orders.account_problem = None
    orders.open_orders_loaded = True
    robot = Robot(
        orders=orders,
        symbols=["NVDA", "AAPL"],
        strategy_name="sma_cross",
        strategy_params={"fast": 1, "slow": 2},
        account=lambda: world.snapshot,
        is_stale=lambda symbol, now: world.stale,
        last_price=lambda symbol: world.prices.get(symbol),
        market_open=lambda: world.open,
        history=world.history,
        clock=lambda: world.now,
        **kwargs,
    )
    return robot, broker


async def started(robot):
    robot.request_start()
    await robot._task
    return robot


def kinds(robot):
    return [(a.kind, a.symbol) for a in reversed(robot.activity)]


async def test_warms_up_from_history_then_buys_on_a_live_crossing():
    world = World()
    robot, broker = make(world)
    await started(robot)
    assert robot.enabled and not robot.warming

    await robot.handle(bar("NVDA", 11, 9))

    assert broker.sent == [("buy", "NVDA", 49)]
    assert kinds(robot)[-2:] == [("signal", "NVDA"), ("order", "NVDA")]
    assert robot.activity[0].message == "Sent a market order to buy 49 shares at about $101.00."


async def test_sells_every_free_share_on_a_crossing_down():
    world = World(NVDA="30")
    robot, broker = make(world)
    await started(robot)
    await robot.handle(bar("NVDA", 11, 9))
    await robot.handle(bar("NVDA", 5, 10))
    assert broker.sent[-1] == ("sell", "NVDA", 30)


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        (lambda w, r: setattr(w, "open", False), "Skipped: the market is closed."),
        (lambda w, r: setattr(w, "now", w.now + timedelta(minutes=5)), "Skipped: the bar is more than 3 minutes old."),
        (lambda w, r: r.orders.risk.set_emergency_stop(True, w.now), "Skipped: The emergency stop is on. No new orders go out until it is turned off."),
        (lambda w, r: setattr(w, "stale", True), "Skipped: No fresh price for NVDA, so its last price can't be trusted."),
    ],
)
async def test_skips_signals_it_should_not_trade_and_says_why(setup, message):
    world = World()
    robot, broker = make(world)
    await started(robot)
    setup(world, robot)
    await robot.handle(bar("NVDA", 11, 9))
    assert broker.sent == []
    assert robot.activity[0].message == message


async def test_nothing_to_sell_is_skipped():
    world = World()
    robot, broker = make(world)
    await started(robot)
    await robot.handle(bar("NVDA", 11, 9))
    world.snapshot = AccountSnapshot(D("100000"), D("50000"), D("100000"), False, world.now)
    robot.orders.orders.clear()
    await robot.handle(bar("NVDA", 5, 10))
    assert robot.activity[0].message == "Skipped: nothing to sell."


async def test_listens_only_while_on_and_only_to_its_symbols():
    world = World()
    robot, broker = make(world)
    robot.on_event(bar("NVDA", 11, 9))
    assert robot._queue.empty()

    await started(robot)
    robot.on_event(bar("TSLA", 11, 9))
    robot.on_event(bar("NVDA", 11, 9))
    assert robot._queue.qsize() == 1

    task = asyncio.create_task(robot.run())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    assert broker.sent == [("buy", "NVDA", 49)]


async def test_stopping_during_warm_up_keeps_it_off():
    world = World()
    robot, _ = make(world)
    robot.request_start()
    robot.stop()
    await robot._task
    assert not robot.enabled and not robot.warming


async def test_restarting_during_warm_up_runs_only_the_new_strategy():
    world = World()
    robot, _ = make(world)
    gate = asyncio.Event()

    async def slow_history(symbol, now):
        await gate.wait()
        return await world.history(symbol, now)

    robot.history = slow_history
    robot.request_start()
    first = robot._task
    await asyncio.sleep(0)
    robot.stop()
    robot.request_start("zscore")
    gate.set()
    await asyncio.gather(first, robot._task)
    assert robot.enabled and robot.strategy.name == "zscore"
    assert [a.message for a in robot.activity if a.message.startswith("Robot on")] == ["Robot on: Mean reversion on NVDA, AAPL."]


async def test_a_failed_start_turns_the_robot_off_instead_of_hanging():
    world = World()
    robot, _ = make(world)

    async def broken_history(symbol, now):
        return [None]

    robot.history = broken_history
    await started(robot)
    assert not robot.enabled and not robot.warming
    assert robot.activity[0].message == "The robot could not start (AttributeError)."


async def test_closing_cancels_a_warm_up_in_progress():
    world = World()
    robot, _ = make(world)

    async def never(symbol, now):
        await asyncio.Event().wait()

    robot.history = never
    robot.request_start()
    await asyncio.sleep(0)
    await asyncio.wait_for(robot.close(), 1)
    assert robot._task.done() and not robot.warming


async def test_ignores_a_snapshot_bar_that_is_still_forming():
    world = World()
    robot, _ = make(world)
    await started(robot)
    robot.on_event(bar("NVDA", 11, 10))
    assert robot._queue.empty()
    at = T0 + timedelta(minutes=10)
    robot.on_event(Bar("NVDA", D("11"), D("11"), D("11"), D("11"), 100, at, at + timedelta(seconds=60)))
    robot.on_event(bar("NVDA", 11, 9))
    assert robot._queue.qsize() == 2


async def test_missing_history_is_reported_and_it_still_starts():
    world = World()
    world.history_error = httpx.ConnectError("offline")
    robot, _ = make(world)
    await started(robot)
    assert robot.enabled
    assert [a.kind for a in robot.activity].count("error") == 2


async def test_rejects_an_unknown_strategy():
    world = World()
    robot, _ = make(world)
    with pytest.raises(StrategyError):
        robot.request_start("momentum")
    assert not robot.warming

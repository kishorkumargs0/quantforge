import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from quantforge.marketdata import MarketClock
from quantforge.orders import OrderManager, TrackedOrder
from quantforge.strategy import STRATEGIES

log = logging.getLogger(__name__)

CLOSE_BUFFER = timedelta(seconds=15)
ACCOUNT_CHECK_SECONDS = 300


def market_is_open(clock: MarketClock | None, now: datetime) -> bool | None:
    if clock is None:
        return None
    return clock.is_open and now < clock.next_close - CLOSE_BUFFER


def _time(value):
    return value.isoformat() if value else None


def order_json(order: TrackedOrder) -> dict:
    return {
        "id": order.client_id,
        "symbol": order.symbol,
        "side": order.side.value,
        "qty": order.qty,
        "state": order.state.value,
        "reference_price": format(order.reference_price, "f"),
        "filled_qty": order.filled_qty,
        "filled_avg_price": format(order.filled_avg_price, "f") if order.filled_avg_price is not None else None,
        "reason": order.reason,
        "error": order.error,
        "created_at": _time(order.created_at),
        "updated_at": _time(order.updated_at),
    }


def robot_json(service) -> dict:
    robot = service.robot
    orders: OrderManager | None = service.orders
    clock = service.clock
    body = {
        "available": robot is not None,
        "enabled": bool(robot and robot.enabled),
        "warming": bool(robot and robot.warming),
        "strategy": None,
        "symbols": robot.symbols if robot else [],
        "market_open": market_is_open(clock, datetime.now(timezone.utc)),
        "blocks": [{"reason": r.reason.value, "message": r.message} for r in orders.gate() + orders.buy_gate()] if orders else [],
        "orders": [order_json(o) for o in orders.recent(50)] if orders else [],
        "activity": [],
        "unavailable_reason": service.robot_unavailable,
    }
    if robot:
        info = STRATEGIES[robot.strategy_name]
        body["strategy"] = {"name": info.name, "title": info.title}
        body["activity"] = [
            {"at": a.at.isoformat(), "kind": a.kind, "symbol": a.symbol, "message": a.message} for a in list(robot.activity)[:50]
        ]
    return body


async def keep_orders_current(orders: OrderManager, interval: float, apply_safe_config: bool) -> None:
    checked_at = time.monotonic()
    while True:
        if orders.safe_account is not True or time.monotonic() - checked_at >= ACCOUNT_CHECK_SECONDS:
            await orders.check_account(apply_safe_config)
            checked_at = time.monotonic()
        try:
            await orders.load_open_orders()
        except Exception as e:
            log.warning("could not load open orders: %r", e)
        await orders.sync()
        await asyncio.sleep(interval)

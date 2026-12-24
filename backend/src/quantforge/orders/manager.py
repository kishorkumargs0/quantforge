import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx

from quantforge.portfolio import AccountSnapshot
from quantforge.risk import OrderRequest, Pending, RejectReason, Rejection, RiskDecision, RiskEngine
from quantforge.strategy import Side

from .broker import AlpacaBroker
from .model import OrderState, TrackedOrder, order_from_alpaca

log = logging.getLogger(__name__)

UNKNOWN_GIVE_UP = timedelta(minutes=2)
KEEP_FINISHED = 200


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_safe_config(config: dict) -> bool:
    return config.get("no_shorting") is True and str(config.get("max_margin_multiplier")) == "1"


def _detail(e: httpx.HTTPStatusError) -> str:
    try:
        message = json.loads(e.response.content).get("message")
    except (ValueError, AttributeError):
        message = None
    return f"Alpaca refused the order ({e.response.status_code}): {message}" if message else f"Alpaca refused the order ({e.response.status_code})."


class OrderManager:
    def __init__(self, broker: AlpacaBroker, risk: RiskEngine, *, mode: str = "paper", allow_live: bool = False, clock: Callable[[], datetime] = _utcnow):
        self.broker = broker
        self.risk = risk
        self.mode = mode
        self.allow_live = allow_live
        self.clock = clock
        self.orders: dict[str, TrackedOrder] = {}
        self.safe_account: bool | None = None
        self.account_problem: str | None = "Checking the account settings at Alpaca."
        self.open_orders_loaded = False
        self._lock = asyncio.Lock()

    def pending(self, account: AccountSnapshot | None) -> Pending:
        account_time = account.fetched_at if account else None
        buys: dict[str, Decimal] = {}
        sells: dict[str, int] = {}
        for order in self.orders.values():
            value = order.reserved_value(account_time)
            if value:
                buys[order.symbol] = buys.get(order.symbol, Decimal(0)) + value
            held = account.held(order.symbol) if account else None
            shares = order.reserved_shares(account_time, account_counts_open_sells=held is not None and held.qty_available is not None)
            if shares:
                sells[order.symbol] = sells.get(order.symbol, 0) + shares
        return Pending(buys, sells)

    def recent(self, limit: int = 50) -> list[TrackedOrder]:
        return sorted(self.orders.values(), key=lambda o: o.created_at, reverse=True)[:limit]

    def gate(self) -> list[Rejection]:
        found = []
        if self.mode != "paper" and not self.allow_live:
            found.append(Rejection(RejectReason.LIVE_NOT_ALLOWED, "This server points at a live account and ALLOW_LIVE_TRADING is off, so no orders go out."))
        if self.safe_account is not True:
            found.append(Rejection(RejectReason.UNSAFE_ACCOUNT, self.account_problem or "The account settings at Alpaca haven't been confirmed safe."))
        if not self.open_orders_loaded:
            found.append(Rejection(RejectReason.ORDERS_NOT_LOADED, "The orders already open at Alpaca haven't loaded yet."))
        return found

    def buy_gate(self) -> list[Rejection]:
        symbols = sorted({o.symbol for o in self.orders.values() if o.unpriced_buy})
        if not symbols:
            return []
        return [
            Rejection(RejectReason.UNPRICED_ORDER, f"An earlier buy of {', '.join(symbols)} is still open and its cost isn't known yet, so new buys wait for it.")
        ]

    async def check_account(self, apply: bool) -> bool:
        try:
            config = await self.broker.account_config()
            if not is_safe_config(config) and apply:
                config = await self.broker.make_config_safe()
            self.safe_account = is_safe_config(config)
            self.account_problem = (
                None
                if self.safe_account
                else "Turn on no shorting and set the margin multiplier to 1 for this Alpaca account, or set ALPACA_APPLY_SAFE_CONFIG=true."
            )
        except Exception as e:
            self.safe_account = None
            self.account_problem = f"Could not read the account settings from Alpaca: {e.__class__.__name__}."
        return self.safe_account is True

    async def load_open_orders(self) -> int:
        now = self.clock()
        loaded = 0
        for raw in await self.broker.open_orders():
            order = order_from_alpaca(raw, now)
            known = self.orders.get(order.client_id)
            if known is None:
                self.orders[order.client_id] = order
                loaded += 1
            elif known.state in (OrderState.FAILED, OrderState.REJECTED):
                known.apply(raw, now)
                known.error = None
        self.open_orders_loaded = True
        return loaded

    async def place(self, request: OrderRequest, account: AccountSnapshot | None, *, stale: bool, reason: str) -> tuple[TrackedOrder | None, RiskDecision]:
        async with self._lock:
            now = self.clock()
            decision = self.risk.check(request, account, stale=stale, now=now, pending=self.pending(account))
            gate = self.gate() + (self.buy_gate() if request.side is Side.BUY else [])
            if gate:
                decision = RiskDecision(decision.order, tuple(gate) + decision.rejections)
            if not decision.approved:
                return None, decision

            order = TrackedOrder(
                client_id=f"qf-{uuid.uuid4().hex[:24]}",
                symbol=decision.order.symbol,
                side=decision.order.side,
                qty=decision.order.qty,
                reference_price=decision.order.price,
                reason=reason,
                created_at=now,
            )
            self.orders[order.client_id] = order
            try:
                order.apply(await self.broker.submit(order), self.clock())
            except Exception as e:
                refused = isinstance(e, httpx.HTTPStatusError) and e.response.is_client_error and e.response.status_code != 408
                if refused:
                    order.state = OrderState.REJECTED
                    order.error = _detail(e)
                    order.updated_at = self.clock()
                    return order, decision
                order.state = OrderState.UNKNOWN
                order.error = f"No clear answer from Alpaca ({e.__class__.__name__}). Checking whether it arrived."
            self._trim()
            return order, decision

    async def sync(self) -> None:
        for order in [o for o in self.orders.values() if not o.terminal]:
            try:
                order.apply(await self.broker.fetch(order.client_id), self.clock())
                order.error = None if order.state is not OrderState.REJECTED else order.error
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404 and order.state in (OrderState.SENDING, OrderState.UNKNOWN) and self.clock() - order.created_at > UNKNOWN_GIVE_UP:
                    order.state = OrderState.FAILED
                    order.error = "The order never reached Alpaca."
                    order.updated_at = self.clock()
            except Exception as e:
                log.warning("order sync failed for %s: %s", order.client_id, repr(e))

    def _trim(self) -> None:
        finished = sorted((o for o in self.orders.values() if o.terminal), key=lambda o: o.created_at)
        for order in finished[: max(0, len(finished) - KEEP_FINISHED)]:
            del self.orders[order.client_id]

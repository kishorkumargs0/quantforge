import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from quantforge.marketdata import Bar, MarketEvent
from quantforge.orders import OrderManager, OrderState
from quantforge.portfolio import AccountSnapshot
from quantforge.risk import OrderRequest
from quantforge.strategy import STRATEGIES, Side, Strategy, build_strategy

log = logging.getLogger(__name__)

MAX_BAR_AGE = timedelta(minutes=3)
MIN_SNAPSHOT_BAR_AGE = timedelta(seconds=62)
HISTORY_DAYS = 5


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _usd(value: Decimal) -> str:
    return f"${value:,.2f}"


@dataclass(frozen=True)
class Activity:
    at: datetime
    kind: str
    message: str
    symbol: str | None = None


class Robot:
    def __init__(
        self,
        *,
        orders: OrderManager,
        symbols: list[str],
        strategy_name: str,
        strategy_params: dict | None = None,
        account: Callable[[], AccountSnapshot | None],
        is_stale: Callable[[str, datetime], bool],
        last_price: Callable[[str], Decimal | None],
        market_open: Callable[[], bool | None],
        history: Callable[[str, datetime], Awaitable[list[Bar]]],
        clock: Callable[[], datetime] = _utcnow,
    ):
        self.strategy_params = dict(strategy_params or {})
        build_strategy(strategy_name, **self.strategy_params)
        self.orders = orders
        self.symbols = [s.upper() for s in symbols]
        self.strategy_name = strategy_name
        self.account = account
        self.is_stale = is_stale
        self.last_price = last_price
        self.market_open = market_open
        self.history = history
        self.clock = clock
        self.enabled = False
        self.warming = False
        self.strategy: Strategy | None = None
        self.activity: deque[Activity] = deque(maxlen=200)
        self._queue: asyncio.Queue[Bar] = asyncio.Queue(maxsize=10_000)
        self._ready = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._run_id = 0

    def note(self, kind: str, message: str, symbol: str | None = None) -> None:
        self.activity.appendleft(Activity(self.clock(), kind, message, symbol))
        log.info("robot %s %s %s", kind, symbol or "", message)

    def _still_forming(self, bar: Bar) -> bool:
        from_snapshot = bar.received_at <= bar.timestamp
        return from_snapshot and self.clock() - bar.timestamp < MIN_SNAPSHOT_BAR_AGE

    def on_event(self, event: MarketEvent) -> None:
        if (self.enabled or self.warming) and isinstance(event, Bar) and event.symbol in self.symbols and not self._still_forming(event):
            if self._queue.full():
                self._queue.get_nowait()
            self._queue.put_nowait(event)

    def request_start(self, strategy_name: str | None = None) -> None:
        if self.enabled or self.warming:
            return
        if strategy_name and strategy_name != self.strategy_name:
            build_strategy(strategy_name)
            self.strategy_name = strategy_name
            self.strategy_params = {}
        self.warming = True
        self._ready.clear()
        self._run_id += 1
        self._task = asyncio.ensure_future(self._start(self._run_id))

    async def _start(self, run_id: int) -> None:
        try:
            await self._warm_up(run_id)
        except Exception as e:
            log.exception("robot failed to start")
            if run_id == self._run_id:
                self.stop(f"The robot could not start ({e.__class__.__name__}).")

    async def _warm_up(self, run_id: int) -> None:
        if run_id != self._run_id:
            return
        strategy = build_strategy(self.strategy_name, **self.strategy_params)
        now = self.clock()
        this_minute = now.replace(second=0, microsecond=0)
        title = STRATEGIES[self.strategy_name].title
        self.note("info", f"Warming up {title} on {len(self.symbols)} stocks from recent price history.")
        for symbol in self.symbols:
            try:
                bars = await self.history(symbol, now)
            except Exception as e:
                if run_id != self._run_id:
                    return
                self.note("error", f"Could not load price history ({e.__class__.__name__}). It will warm up from live bars instead.", symbol)
                continue
            if run_id != self._run_id:
                return
            for bar in bars:
                if bar.timestamp < this_minute:
                    strategy.on_bar(bar)
        self.strategy = strategy
        self.warming = False
        self.enabled = True
        self._ready.set()
        self.note("info", f"Robot on: {title} on {', '.join(self.symbols)}.")

    def stop(self, why: str = "Robot off.") -> None:
        was_running = self.enabled or self.warming
        self._run_id += 1
        self.enabled = False
        self.warming = False
        self._ready.set()
        if was_running:
            self.note("info", why)

    async def close(self) -> None:
        self.stop("Robot off: the server is shutting down.")
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def run(self) -> None:
        while True:
            bar = await self._queue.get()
            await self._ready.wait()
            if not self.enabled:
                continue
            try:
                await self.handle(bar)
            except Exception:
                log.exception("robot failed on %s", bar)
                self.note("error", "Something went wrong handling this bar. The robot keeps running.", bar.symbol)

    async def handle(self, bar: Bar) -> None:
        signal = self.strategy.on_bar(bar) if self.strategy else None
        if signal is None:
            return
        now = self.clock()
        symbol = signal.symbol
        self.note("signal", f"{signal.side.value.title()} signal: {signal.reason}.", symbol)
        if now - bar.timestamp > MAX_BAR_AGE:
            self.note("skip", "Skipped: the bar is more than 3 minutes old.", symbol)
            return
        if self.market_open() is not True:
            self.note("skip", "Skipped: the market is closed.", symbol)
            return

        account = self.account()
        price = self.last_price(symbol) or bar.close
        pending = self.orders.pending(account)
        risk = self.orders.risk
        if signal.side is Side.BUY:
            qty = risk.max_buy_shares(symbol, price, account, now, pending)
            if qty <= 0:
                blocks = risk.buy_blocks(account, now)
                why = blocks[0].message if blocks else "The risk limits leave no room for another buy."
                self.note("skip", f"Skipped: {why}", symbol)
                return
        else:
            held = account.held(symbol) if account else None
            qty = int(held.sellable) - pending.sell_qty.get(symbol, 0) if held else 0
            if qty <= 0:
                self.note("skip", "Skipped: nothing to sell.", symbol)
                return

        order, decision = await self.orders.place(OrderRequest(symbol, signal.side, qty, price), account, stale=self.is_stale(symbol, now), reason=signal.reason)
        if order is None:
            self.note("skip", f"Skipped: {' '.join(r.message for r in decision.rejections)}", symbol)
        elif order.state is OrderState.REJECTED:
            self.note("error", order.error or "Alpaca refused the order.", symbol)
        else:
            self.note("order", f"Sent a market order to {signal.side.value} {qty} shares at about {_usd(price)}.", symbol)

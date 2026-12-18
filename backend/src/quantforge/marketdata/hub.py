import asyncio
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from .events import MarketEvent
from .source import MarketDataSource
from .state import MarketState

log = logging.getLogger(__name__)


class Subscription:
    def __init__(self, maxsize: int):
        self._queue: asyncio.Queue[MarketEvent] = asyncio.Queue(maxsize)
        self.lagged = False

    def offer(self, event: MarketEvent) -> None:
        if self._queue.full():
            self._queue.get_nowait()
            self.lagged = True
        self._queue.put_nowait(event)

    async def get(self) -> MarketEvent:
        return await self._queue.get()

    def drain(self) -> list[MarketEvent]:
        events = []
        while not self._queue.empty():
            events.append(self._queue.get_nowait())
        return events


class MarketHub:
    def __init__(self, source: MarketDataSource, state: MarketState, *, queue_size: int = 1024):
        self.source = source
        self.state = state
        self.queue_size = queue_size
        self._subscriptions: set[Subscription] = set()
        self._listeners: list[Callable[[MarketEvent], object]] = []

    @property
    def subscriber_count(self) -> int:
        return len(self._subscriptions)

    @contextmanager
    def subscribe(self) -> Iterator[Subscription]:
        sub = Subscription(self.queue_size)
        self._subscriptions.add(sub)
        try:
            yield sub
        finally:
            self._subscriptions.discard(sub)

    def add_listener(self, listener: Callable[[MarketEvent], object]) -> None:
        self._listeners.append(listener)

    def publish(self, event: MarketEvent) -> bool:
        if not self.state.apply(event):
            return False
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:
                log.exception("market data listener failed on %s", event)
        for sub in self._subscriptions:
            sub.offer(event)
        return True

    async def run(self) -> None:
        async for event in self.source.events():
            self.publish(event)

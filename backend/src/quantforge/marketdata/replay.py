from collections.abc import AsyncIterator, Iterable

from .events import MarketEvent
from .source import StreamStatus


class ReplaySource:
    def __init__(self, events: Iterable[MarketEvent]):
        self._events = events
        self.status = StreamStatus.DISCONNECTED

    async def events(self) -> AsyncIterator[MarketEvent]:
        self.status = StreamStatus.LIVE
        for event in self._events:
            yield event
        self.status = StreamStatus.STOPPED

from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Protocol

from .events import MarketEvent


class StreamStatus(StrEnum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    LIVE = "live"
    RECONNECTING = "reconnecting"
    STOPPED = "stopped"


class MarketDataSource(Protocol):

    status: StreamStatus

    def events(self) -> AsyncIterator[MarketEvent]: ...

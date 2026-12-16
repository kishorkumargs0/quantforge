from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .events import Bar, MarketEvent, Quote, Trade


@dataclass
class SymbolState:
    quote: Quote | None = None
    trade: Trade | None = None
    bar: Bar | None = None
    last_received_at: datetime | None = None


@dataclass
class MarketState:

    stale_after: timedelta
    symbols: dict[str, SymbolState] = field(default_factory=dict)

    def apply(self, event: MarketEvent) -> bool:
        state = self.symbols.setdefault(event.symbol, SymbolState())
        attr = {Quote: "quote", Trade: "trade", Bar: "bar"}[type(event)]
        current = getattr(state, attr)
        if current is not None:
            if event.timestamp < current.timestamp:
                return False
            if replace(current, received_at=event.received_at) == event:
                return False
        setattr(state, attr, event)
        state.last_received_at = event.received_at
        return True

    def is_stale(self, symbol: str, now: datetime) -> bool:
        state = self.symbols.get(symbol)
        if state is None or state.last_received_at is None:
            return True
        return now - state.last_received_at > self.stale_after

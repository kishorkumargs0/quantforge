from dataclasses import replace

from .events import Bar, MarketEvent, Trade


class CandleBuilder:
    def __init__(self) -> None:
        self._current: dict[str, Bar] = {}
        self._official: set[str] = set()

    def candle(self, symbol: str) -> Bar | None:
        return self._current.get(symbol)

    def apply(self, event: MarketEvent) -> Bar | None:
        current = self._current.get(event.symbol)
        if isinstance(event, Trade):
            minute = event.timestamp.replace(second=0, microsecond=0)
            if current is None or minute > current.timestamp:
                self._official.discard(event.symbol)
                candle = Bar(
                    symbol=event.symbol,
                    open=event.price,
                    high=event.price,
                    low=event.price,
                    close=event.price,
                    volume=event.size,
                    timestamp=minute,
                    received_at=event.received_at,
                )
            elif minute == current.timestamp and event.symbol not in self._official:
                candle = replace(
                    current,
                    high=max(current.high, event.price),
                    low=min(current.low, event.price),
                    close=event.price,
                    volume=current.volume + event.size,
                    received_at=event.received_at,
                )
            else:
                return None
        elif isinstance(event, Bar):
            if current is not None and event.timestamp < current.timestamp:
                return None
            self._official.add(event.symbol)
            candle = event
        else:
            return None
        self._current[event.symbol] = candle
        return candle

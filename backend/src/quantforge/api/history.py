import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time as clock_time, timedelta, timezone
from zoneinfo import ZoneInfo

from quantforge.marketdata import AlpacaRest, Bar

MARKET_TZ = ZoneInfo("America/New_York")
SYMBOL = re.compile(r"^[A-Z][A-Z.]{0,9}$")


class ChartRequestError(Exception):
    pass


@dataclass(frozen=True)
class ChartRange:
    timeframe: str
    lookback_days: int
    sessions: int | None = None


RANGES = {
    "1D": ChartRange("1Min", 7, sessions=1),
    "5D": ChartRange("5Min", 14, sessions=5),
    "1M": ChartRange("1Hour", 31),
    "6M": ChartRange("1Day", 183),
    "1Y": ChartRange("1Day", 366),
}


def history_start(now: datetime, lookback_days: int) -> datetime:
    day = now.astimezone(MARKET_TZ).date() - timedelta(days=lookback_days)
    return datetime.combine(day, clock_time(), MARKET_TZ)


def last_sessions(bars: list[Bar], sessions: int) -> list[Bar]:
    dates = sorted({bar.timestamp.astimezone(MARKET_TZ).date() for bar in bars})
    keep = set(dates[-sessions:])
    return [bar for bar in bars if bar.timestamp.astimezone(MARKET_TZ).date() in keep]


def bar_json(bar: Bar) -> dict:
    return {
        "t": bar.timestamp.isoformat(),
        "o": format(bar.open, "f"),
        "h": format(bar.high, "f"),
        "l": format(bar.low, "f"),
        "c": format(bar.close, "f"),
        "v": bar.volume,
    }


class BarHistory:
    def __init__(self, rest: AlpacaRest, *, ttl: float = 30.0, clock: Callable[[], float] = time.monotonic):
        self.rest = rest
        self.ttl = ttl
        self._clock = clock
        self._cache: dict[tuple[str, str], tuple[float, dict]] = {}
        self._pending: dict[tuple[str, str], asyncio.Task] = {}

    async def get(self, symbol: str, range_name: str, now: datetime | None = None) -> dict:
        if not SYMBOL.match(symbol):
            raise ChartRequestError(f"{symbol!r} is not a valid symbol")
        if range_name not in RANGES:
            raise ChartRequestError(f"{range_name!r} is not a chart range; use one of {', '.join(RANGES)}")

        key = (symbol, range_name)
        cached = self._cache.get(key)
        if cached and self._clock() < cached[0]:
            return cached[1]

        task = self._pending.get(key)
        if task is None:
            task = asyncio.ensure_future(self._load(symbol, range_name, now or datetime.now(timezone.utc)))
            self._pending[key] = task
            task.add_done_callback(lambda done: self._pending.pop(key, None) if self._pending.get(key) is done else None)
        return await asyncio.shield(task)

    async def _load(self, symbol: str, range_name: str, now: datetime) -> dict:
        chart = RANGES[range_name]
        bars = await self.rest.bars(symbol, chart.timeframe, history_start(now, chart.lookback_days))
        if chart.sessions is not None:
            bars = last_sessions(bars, chart.sessions)
        payload = {"symbol": symbol, "range": range_name, "timeframe": chart.timeframe, "bars": [bar_json(b) for b in bars]}
        moment = self._clock()
        for stale in [k for k, (expires, _) in self._cache.items() if expires <= moment]:
            del self._cache[stale]
        self._cache[(symbol, range_name)] = (moment + self.ttl, payload)
        return payload

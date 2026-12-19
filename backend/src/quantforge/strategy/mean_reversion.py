from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quantforge.marketdata import Bar

from .indicators import MAX_WINDOW, RollingWindow
from .signals import Side, Signal


@dataclass
class _ZState:
    window: RollingWindow
    z: Decimal | None = None
    last: datetime | None = None


class ZScoreMeanReversion:
    name = "zscore"

    def __init__(self, lookback: int = 20, entry: Decimal = Decimal("-2"), exit: Decimal = Decimal("0")):
        if not 2 <= lookback <= MAX_WINDOW:
            raise ValueError(f"lookback must be between 2 and {MAX_WINDOW}")
        if not entry < exit:
            raise ValueError("entry must be below exit")
        reach = Decimal(lookback - 1).sqrt()
        if entry < -reach or exit > reach:
            raise ValueError(f"with a lookback of {lookback} the z-score stays between -{reach:.2f} and {reach:.2f}, so entry and exit must be inside that range")
        self.lookback = lookback
        self.entry = Decimal(entry)
        self.exit = Decimal(exit)
        self.warmup = lookback
        self._states: dict[str, _ZState] = {}

    def on_bar(self, bar: Bar) -> Signal | None:
        state = self._states.get(bar.symbol)
        if state is None:
            state = self._states[bar.symbol] = _ZState(RollingWindow(self.lookback))
        if state.last is not None and bar.timestamp <= state.last:
            return None
        state.last = bar.timestamp
        state.window.push(bar.close)
        stdev = state.window.stdev()
        if not stdev:
            return None

        z = (bar.close - state.window.mean()) / stdev
        previous, state.z = state.z, z
        if previous is None:
            return None
        if previous > self.entry >= z:
            return self._signal(bar, Side.BUY, f"Price fell {abs(z):.1f} standard deviations below its {self.lookback}-bar average")
        if previous < self.exit <= z:
            return self._signal(bar, Side.SELL, f"Price returned to its {self.lookback}-bar average")
        return None

    def _signal(self, bar: Bar, side: Side, reason: str) -> Signal:
        return Signal(bar.symbol, side, bar.close, bar.timestamp, self.name, reason)

from dataclasses import dataclass, field
from datetime import datetime

from quantforge.marketdata import Bar

from .indicators import MAX_WINDOW, RollingWindow
from .signals import Side, Signal


@dataclass
class _CrossState:
    fast: RollingWindow
    slow: RollingWindow
    side: int = 0
    last: datetime | None = field(default=None)


class MovingAverageCrossover:
    name = "sma_cross"

    def __init__(self, fast: int = 20, slow: int = 50):
        if not 1 <= fast < slow:
            raise ValueError("fast must be at least 1 and shorter than slow")
        if slow > MAX_WINDOW:
            raise ValueError(f"slow can be at most {MAX_WINDOW}")
        self.fast = fast
        self.slow = slow
        self.warmup = slow
        self._states: dict[str, _CrossState] = {}

    def on_bar(self, bar: Bar) -> Signal | None:
        state = self._states.get(bar.symbol)
        if state is None:
            state = self._states[bar.symbol] = _CrossState(RollingWindow(self.fast), RollingWindow(self.slow))
        if state.last is not None and bar.timestamp <= state.last:
            return None
        state.last = bar.timestamp
        state.fast.push(bar.close)
        state.slow.push(bar.close)
        if not state.slow.ready:
            return None

        gap = state.fast.mean() - state.slow.mean()
        side = (gap > 0) - (gap < 0)
        if side == 0:
            return None
        previous, state.side = state.side, side
        if previous == -1 and side == 1:
            return self._signal(bar, Side.BUY, f"MA {self.fast} crossed above MA {self.slow}")
        if previous == 1 and side == -1:
            return self._signal(bar, Side.SELL, f"MA {self.fast} crossed below MA {self.slow}")
        return None

    def _signal(self, bar: Bar, side: Side, reason: str) -> Signal:
        return Signal(bar.symbol, side, bar.close, bar.timestamp, self.name, reason)

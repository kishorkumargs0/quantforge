from collections.abc import Iterable

from quantforge.marketdata import Bar

from .base import Strategy
from .signals import Side, Signal


def run_strategy(strategy: Strategy, bars: Iterable[Bar]) -> list[Signal]:
    return [signal for bar in bars if (signal := strategy.on_bar(bar)) is not None]


def long_only(signals: Iterable[Signal]) -> list[Signal]:
    holding: set[str] = set()
    taken = []
    for signal in signals:
        if signal.side is Side.BUY and signal.symbol not in holding:
            holding.add(signal.symbol)
            taken.append(signal)
        elif signal.side is Side.SELL and signal.symbol in holding:
            holding.discard(signal.symbol)
            taken.append(signal)
    return taken

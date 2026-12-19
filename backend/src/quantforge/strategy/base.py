from typing import Protocol

from quantforge.marketdata import Bar

from .signals import Signal


class Strategy(Protocol):
    name: str
    warmup: int

    def on_bar(self, bar: Bar) -> Signal | None: ...

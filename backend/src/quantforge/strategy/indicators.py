from collections import deque
from decimal import Decimal

MAX_WINDOW = 10_000


class RollingWindow:
    def __init__(self, length: int):
        if not 1 <= length <= MAX_WINDOW:
            raise ValueError(f"window length must be between 1 and {MAX_WINDOW}")
        self.length = length
        self._values: deque[Decimal] = deque(maxlen=length)

    @property
    def ready(self) -> bool:
        return len(self._values) == self.length

    def push(self, value: Decimal) -> None:
        self._values.append(value)

    def mean(self) -> Decimal | None:
        if not self.ready:
            return None
        return sum(self._values, Decimal(0)) / self.length

    def stdev(self) -> Decimal | None:
        mean = self.mean()
        if mean is None:
            return None
        variance = sum(((v - mean) ** 2 for v in self._values), Decimal(0)) / self.length
        return variance.sqrt()

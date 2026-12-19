from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Signal:
    symbol: str
    side: Side
    price: Decimal
    timestamp: datetime
    strategy: str
    reason: str

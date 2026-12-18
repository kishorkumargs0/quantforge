from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    symbol: str
    price: Decimal
    size: int
    timestamp: datetime
    received_at: datetime
    id: int | None = None


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    bid: Decimal
    bid_size: int
    ask: Decimal
    ask_size: int
    timestamp: datetime
    received_at: datetime

    @property
    def spread(self) -> Decimal | None:
        if self.bid <= 0 or self.ask <= 0:
            return None
        return self.ask - self.bid


@dataclass(frozen=True, slots=True)
class Bar:
    symbol: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    timestamp: datetime
    received_at: datetime


MarketEvent = Trade | Quote | Bar


def parse_timestamp(value: str) -> datetime:
    base, _, rest = value.rstrip("Z").partition(".")
    fraction = rest[:6].ljust(6, "0") if rest else "000000"
    return datetime.fromisoformat(f"{base}.{fraction}").replace(tzinfo=timezone.utc)


def parse_event(msg: dict, received_at: datetime) -> MarketEvent | None:
    kind = msg.get("T")
    if kind == "t":
        return Trade(
            symbol=msg["S"],
            price=Decimal(msg["p"]),
            size=int(msg["s"]),
            timestamp=parse_timestamp(msg["t"]),
            received_at=received_at,
            id=msg.get("i"),
        )
    if kind == "q":
        return Quote(
            symbol=msg["S"],
            bid=Decimal(msg["bp"]),
            bid_size=int(msg["bs"]),
            ask=Decimal(msg["ap"]),
            ask_size=int(msg["as"]),
            timestamp=parse_timestamp(msg["t"]),
            received_at=received_at,
        )
    if kind == "b":
        return Bar(
            symbol=msg["S"],
            open=Decimal(msg["o"]),
            high=Decimal(msg["h"]),
            low=Decimal(msg["l"]),
            close=Decimal(msg["c"]),
            volume=int(msg["v"]),
            timestamp=parse_timestamp(msg["t"]),
            received_at=received_at,
        )
    return None

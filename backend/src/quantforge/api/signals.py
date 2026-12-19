from datetime import datetime
from decimal import Decimal

from quantforge.marketdata import Bar
from quantforge.strategy import Signal


def bar_from_json(symbol: str, raw: dict) -> Bar:
    at = datetime.fromisoformat(raw["t"])
    return Bar(
        symbol=symbol,
        open=Decimal(raw["o"]),
        high=Decimal(raw["h"]),
        low=Decimal(raw["l"]),
        close=Decimal(raw["c"]),
        volume=int(raw["v"]),
        timestamp=at,
        received_at=at,
    )


def signal_json(signal: Signal) -> dict:
    return {
        "t": signal.timestamp.isoformat(),
        "side": signal.side.value,
        "price": format(signal.price, "f"),
        "reason": signal.reason,
    }

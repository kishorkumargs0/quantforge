from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quantforge.strategy import Side


class OrderState(StrEnum):
    SENDING = "sending"
    UNKNOWN = "unknown"
    OPEN = "open"
    PARTIAL = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"
    FAILED = "failed"


TERMINAL = {OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED, OrderState.FAILED}
ALPACA_STATES = {
    "filled": OrderState.FILLED,
    "partially_filled": OrderState.PARTIAL,
    "canceled": OrderState.CANCELED,
    "expired": OrderState.CANCELED,
    "done_for_day": OrderState.CANCELED,
    "replaced": OrderState.CANCELED,
    "rejected": OrderState.REJECTED,
}


def _decimal(value) -> Decimal | None:
    return None if value in (None, "") else Decimal(str(value))


def _time(value) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


@dataclass
class TrackedOrder:
    client_id: str
    symbol: str
    side: Side
    qty: int
    reference_price: Decimal
    reason: str
    created_at: datetime
    state: OrderState = OrderState.SENDING
    broker_id: str | None = None
    filled_qty: int = 0
    filled_avg_price: Decimal | None = None
    filled_at: datetime | None = None
    seen_at: datetime | None = None
    settled_at: datetime | None = None
    updated_at: datetime | None = None
    error: str | None = None
    history: list[str] = field(default_factory=list)

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    @property
    def unpriced_buy(self) -> bool:
        return self.side is Side.BUY and not self.terminal and (self.qty <= 0 or self.reference_price <= 0)

    def apply(self, raw: dict, now: datetime) -> None:
        state = ALPACA_STATES.get(str(raw.get("status", "")), OrderState.OPEN)
        self.broker_id = raw.get("id") or self.broker_id
        self.filled_qty = int(_decimal(raw.get("filled_qty")) or 0)
        self.filled_avg_price = _decimal(raw.get("filled_avg_price"))
        self.filled_at = _time(raw.get("filled_at")) or self.filled_at
        self.updated_at = _time(raw.get("updated_at")) or now
        if state is not self.state:
            self.history.append(f"{now.isoformat()} {state.value}")
        self.state = state
        self.seen_at = self.seen_at or now
        if self.terminal and self.settled_at is None:
            self.settled_at = now

    def _awaiting_account(self, account_time: datetime | None) -> bool:
        return self.filled_qty > 0 and (account_time is None or self.settled_at is None or account_time <= self.settled_at)

    def reserved_value(self, account_time: datetime | None) -> Decimal:
        if self.side is not Side.BUY:
            return Decimal(0)
        if not self.terminal:
            return self.qty * self.reference_price
        if self._awaiting_account(account_time):
            return self.filled_qty * (self.filled_avg_price or self.reference_price)
        return Decimal(0)

    def reserved_shares(self, account_time: datetime | None, *, account_counts_open_sells: bool = False) -> int:
        if self.side is not Side.SELL:
            return 0
        if account_counts_open_sells and account_time and self.seen_at and account_time > self.seen_at:
            return 0
        if not self.terminal:
            return self.qty
        return self.filled_qty if self._awaiting_account(account_time) else 0


def order_from_alpaca(raw: dict, now: datetime) -> TrackedOrder:
    order = TrackedOrder(
        client_id=str(raw.get("client_order_id") or raw["id"]),
        symbol=str(raw["symbol"]).upper(),
        side=Side(str(raw["side"])),
        qty=int(_decimal(raw.get("qty")) or 0),
        reference_price=_decimal(raw.get("limit_price")) or _decimal(raw.get("stop_price")) or _decimal(raw.get("filled_avg_price")) or Decimal(0),
        reason="Placed on Alpaca, not by this robot run",
        created_at=_time(raw.get("created_at")) or now,
    )
    order.apply(raw, now)
    return order

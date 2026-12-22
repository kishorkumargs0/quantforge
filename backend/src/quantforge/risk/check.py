import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_FLOOR, Decimal
from enum import StrEnum
from pathlib import Path

from quantforge.portfolio import AccountSnapshot
from quantforge.strategy import Side

from .limits import RiskLimits

log = logging.getLogger(__name__)

ACCOUNT_MAX_AGE = timedelta(seconds=60)


class RejectReason(StrEnum):
    EMERGENCY_STOP = "emergency_stop"
    NO_ACCOUNT = "no_account"
    ACCOUNT_BLOCKED = "account_blocked"
    SHORT_POSITION = "short_position"
    STALE_DATA = "stale_data"
    INVALID_ORDER = "invalid_order"
    NOT_HELD = "not_held"
    DAILY_LOSS = "daily_loss"
    MAX_ORDER_VALUE = "max_order_value"
    MAX_POSITION = "max_position"
    MAX_EXPOSURE = "max_exposure"
    MAX_POSITIONS = "max_positions"
    INSUFFICIENT_CASH = "insufficient_cash"


@dataclass(frozen=True)
class OrderRequest:
    symbol: str
    side: Side
    qty: int
    price: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", self.symbol.strip().upper())


@dataclass(frozen=True)
class Rejection:
    reason: RejectReason
    message: str


@dataclass(frozen=True)
class RiskDecision:
    order: OrderRequest
    rejections: tuple[Rejection, ...]

    @property
    def approved(self) -> bool:
        return not self.rejections


def _usd(value: Decimal) -> str:
    return f"${value:,.2f}"


def _pct(value: Decimal) -> str:
    return f"{value * 100:.0f}%"


class RiskEngine:
    def __init__(self, limits: RiskLimits | None = None, *, state_file: Path | None = None):
        self.limits = limits or RiskLimits()
        self.state_file = state_file
        self.emergency_stop = False
        self.stopped_at: datetime | None = None
        if state_file is not None:
            self._load()

    def _load(self) -> None:
        try:
            saved = json.loads(self.state_file.read_text())
            if not isinstance(saved, dict):
                raise ValueError("saved state is not an object")
            self.emergency_stop = saved.get("emergency_stop") is not False
            since = saved.get("since")
            self.stopped_at = datetime.fromisoformat(since) if self.emergency_stop and isinstance(since, str) else None
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.error("could not read %s, starting with the emergency stop on: %s", self.state_file, e)
            self.emergency_stop = True
            self.stopped_at = None

    def _save(self) -> None:
        if self.state_file is None:
            return
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {"emergency_stop": self.emergency_stop, "since": self.stopped_at.isoformat() if self.stopped_at else None}
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload))
        tmp.replace(self.state_file)

    def set_emergency_stop(self, active: bool, now: datetime) -> None:
        if active and not self.emergency_stop:
            self.stopped_at = now
        if not active:
            self.stopped_at = None
        self.emergency_stop = active
        self._save()

    def blocks(self, account: AccountSnapshot | None, now: datetime | None = None) -> list[Rejection]:
        found = []
        if self.emergency_stop:
            found.append(Rejection(RejectReason.EMERGENCY_STOP, "The emergency stop is on. No new orders go out until it is turned off."))
        if account is None:
            found.append(Rejection(RejectReason.NO_ACCOUNT, "The account hasn't loaded from Alpaca yet."))
            return found
        if now is not None and now - account.fetched_at > ACCOUNT_MAX_AGE:
            found.append(Rejection(RejectReason.NO_ACCOUNT, "The account data from Alpaca is more than a minute old."))
        if account.trading_blocked:
            found.append(Rejection(RejectReason.ACCOUNT_BLOCKED, "Alpaca has blocked trading on this account."))
        shorts = sorted(p.symbol for p in account.positions.values() if p.qty < 0)
        if shorts:
            found.append(Rejection(RejectReason.SHORT_POSITION, f"The account is short {', '.join(shorts)}. QuantForge is long only, so close that on Alpaca first."))
        return found

    def buy_blocks(self, account: AccountSnapshot | None, now: datetime | None = None) -> list[Rejection]:
        found = self.blocks(account, now)
        if account is not None and account.day_change_pct <= -self.limits.daily_loss_pct:
            found.append(
                Rejection(
                    RejectReason.DAILY_LOSS,
                    f"The account is down {_pct(-account.day_change_pct)} today, past the {_pct(self.limits.daily_loss_pct)} daily loss stop. Buys resume tomorrow.",
                )
            )
        return found

    def check(self, order: OrderRequest, account: AccountSnapshot | None, *, stale: bool, now: datetime | None = None) -> RiskDecision:
        found = self.buy_blocks(account, now) if order.side is Side.BUY else self.blocks(account, now)
        if stale:
            found.append(Rejection(RejectReason.STALE_DATA, f"No fresh price for {order.symbol}, so its last price can't be trusted."))
        if type(order.qty) is not int or order.qty <= 0 or not isinstance(order.price, Decimal) or not order.price.is_finite() or order.price <= 0:
            found.append(Rejection(RejectReason.INVALID_ORDER, "An order needs a positive share count and price."))
            return RiskDecision(order, tuple(found))
        if account is None:
            return RiskDecision(order, tuple(found))

        held = account.held(order.symbol)
        if order.side is Side.SELL:
            owned = held.qty if held else Decimal(0)
            if order.qty > owned:
                found.append(Rejection(RejectReason.NOT_HELD, f"Selling {order.qty} {order.symbol} would go short; the account holds {owned}."))
            return RiskDecision(order, tuple(found))

        value = order.qty * order.price
        held_value = held.market_value if held else Decimal(0)
        position_cap = self.limits.max_position_pct * account.equity
        exposure_cap = self.limits.max_exposure_pct * account.equity
        if value > self.limits.max_order_value:
            found.append(Rejection(RejectReason.MAX_ORDER_VALUE, f"{_usd(value)} is over the {_usd(self.limits.max_order_value)} limit per order."))
        if held_value + value > position_cap:
            found.append(
                Rejection(
                    RejectReason.MAX_POSITION,
                    f"{order.symbol} would be {_usd(held_value + value)}, over {_pct(self.limits.max_position_pct)} of equity ({_usd(position_cap)}).",
                )
            )
        if account.exposure + value > exposure_cap:
            found.append(
                Rejection(
                    RejectReason.MAX_EXPOSURE,
                    f"Total invested would be {_usd(account.exposure + value)}, over {_pct(self.limits.max_exposure_pct)} of equity ({_usd(exposure_cap)}).",
                )
            )
        if held is None and len(account.positions) >= self.limits.max_positions:
            found.append(Rejection(RejectReason.MAX_POSITIONS, f"The account already holds {len(account.positions)} stocks, the most allowed."))
        if value > account.cash:
            found.append(Rejection(RejectReason.INSUFFICIENT_CASH, f"{_usd(value)} is more than the {_usd(account.cash)} in cash. The robot never borrows."))
        return RiskDecision(order, tuple(found))

    def max_buy_shares(self, symbol: str, price: Decimal, account: AccountSnapshot | None, now: datetime | None = None) -> int:
        if self.buy_blocks(account, now) or account is None or not price.is_finite() or price <= 0:
            return 0
        held = account.held(symbol.strip().upper())
        if held is None and len(account.positions) >= self.limits.max_positions:
            return 0
        held_value = held.market_value if held else Decimal(0)
        room = min(
            self.limits.max_order_value,
            self.limits.max_position_pct * account.equity - held_value,
            self.limits.max_exposure_pct * account.equity - account.exposure,
            account.cash,
        )
        if room <= 0:
            return 0
        return int((room / price).to_integral_value(rounding=ROUND_FLOOR))

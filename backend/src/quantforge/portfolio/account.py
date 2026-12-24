from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from quantforge.marketdata import AlpacaRest


@dataclass(frozen=True, slots=True)
class Position:
    symbol: str
    qty: Decimal
    market_value: Decimal
    avg_entry_price: Decimal
    unrealized_pl: Decimal
    qty_available: Decimal | None = None

    @property
    def sellable(self) -> Decimal:
        return self.qty if self.qty_available is None else min(self.qty, self.qty_available)


@dataclass(frozen=True)
class AccountSnapshot:
    equity: Decimal
    cash: Decimal
    last_equity: Decimal
    trading_blocked: bool
    fetched_at: datetime
    positions: dict[str, Position] = field(default_factory=dict)

    @property
    def exposure(self) -> Decimal:
        return sum((abs(p.market_value) for p in self.positions.values()), Decimal(0))

    @property
    def exposure_pct(self) -> Decimal:
        return self.exposure / self.equity if self.equity > 0 else Decimal(0)

    @property
    def day_change(self) -> Decimal:
        return self.equity - self.last_equity

    @property
    def day_change_pct(self) -> Decimal:
        return self.equity / self.last_equity - 1 if self.last_equity > 0 else Decimal(0)

    def held(self, symbol: str) -> Position | None:
        return self.positions.get(symbol)


def _num(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal(0)


def _required(account: dict, key: str) -> Decimal:
    if account.get(key) is None:
        raise ValueError(f"Alpaca account data has no {key}")
    value = Decimal(str(account[key]))
    if not value.is_finite():
        raise ValueError(f"Alpaca account {key} is not a number")
    return value


def parse_account(account: dict, positions: list[dict], fetched_at: datetime) -> AccountSnapshot:
    blocked = bool(account.get("trading_blocked") or account.get("account_blocked")) or account.get("status", "ACTIVE") != "ACTIVE"
    held = {}
    for raw in positions:
        position = Position(
            symbol=raw["symbol"],
            qty=_num(raw.get("qty")),
            market_value=_num(raw.get("market_value")),
            avg_entry_price=_num(raw.get("avg_entry_price")),
            unrealized_pl=_num(raw.get("unrealized_pl")),
            qty_available=_num(raw["qty_available"]) if raw.get("qty_available") is not None else None,
        )
        if not all(v.is_finite() for v in (position.qty, position.market_value)):
            raise ValueError(f"Alpaca position {position.symbol} is not a number")
        held[position.symbol] = position
    equity = _required(account, "equity")
    last_equity = _required(account, "last_equity")
    if equity <= 0 or last_equity <= 0:
        raise ValueError("Alpaca reported an account worth nothing")
    return AccountSnapshot(
        equity=equity,
        cash=_required(account, "cash"),
        last_equity=last_equity,
        trading_blocked=blocked,
        fetched_at=fetched_at,
        positions=held,
    )


class AlpacaPortfolio:
    def __init__(self, rest: AlpacaRest):
        self.rest = rest

    async def snapshot(self, now: datetime | None = None) -> AccountSnapshot:
        asked_at = now or datetime.now(timezone.utc)
        account = await self.rest.trading_get("/v2/account")
        positions = await self.rest.trading_get("/v2/positions")
        return parse_account(account, positions or [], asked_at)

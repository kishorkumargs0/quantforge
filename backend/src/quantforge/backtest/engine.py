from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal

from quantforge.marketdata import Bar
from quantforge.strategy import Side, Strategy

BPS = Decimal("0.0001")
CENT = Decimal("0.01")
MIN_CASH = Decimal("1")
MAX_CASH = Decimal("1000000000")
MAX_SLIPPAGE_BPS = Decimal("500")


@dataclass(frozen=True)
class BacktestSettings:
    cash: Decimal = Decimal("10000")
    slippage_bps: Decimal = Decimal("5")

    def __post_init__(self) -> None:
        cash = Decimal(self.cash)
        slippage = Decimal(self.slippage_bps)
        if not cash.is_finite() or not MIN_CASH <= cash <= MAX_CASH:
            raise ValueError(f"cash must be between {MIN_CASH} and {MAX_CASH:,}")
        if not slippage.is_finite() or not 0 <= slippage <= MAX_SLIPPAGE_BPS:
            raise ValueError(f"slippage_bps must be between 0 and {MAX_SLIPPAGE_BPS}")
        object.__setattr__(self, "cash", cash.quantize(CENT))
        object.__setattr__(self, "slippage_bps", slippage.quantize(CENT))


@dataclass(frozen=True, slots=True)
class Trade:
    entry_time: datetime
    entry_price: Decimal
    shares: int
    exit_time: datetime | None
    exit_price: Decimal | None
    pnl: Decimal
    return_pct: Decimal
    entry_reason: str
    exit_reason: str | None

    @property
    def is_open(self) -> bool:
        return self.exit_time is None


@dataclass(frozen=True, slots=True)
class EquityPoint:
    timestamp: datetime
    equity: Decimal
    hold: Decimal


@dataclass(frozen=True)
class Stats:
    start_equity: Decimal
    final_equity: Decimal
    total_return: Decimal
    buy_hold_return: Decimal | None
    max_drawdown: Decimal
    trades: int
    wins: int
    win_rate: Decimal | None
    avg_trade_return: Decimal | None
    exposure: Decimal
    costs: Decimal


@dataclass(frozen=True)
class BacktestResult:
    settings: BacktestSettings
    trades: list[Trade]
    equity: list[EquityPoint]
    stats: Stats


@dataclass
class _Position:
    shares: int
    entry_time: datetime
    entry_price: Decimal
    reason: str


def run_backtest(strategy: Strategy, bars: Sequence[Bar], settings: BacktestSettings | None = None) -> BacktestResult:
    settings = settings or BacktestSettings()
    if len({bar.symbol for bar in bars}) > 1:
        raise ValueError("a backtest runs on one symbol at a time")
    if any(later.timestamp <= earlier.timestamp for earlier, later in zip(bars, bars[1:])):
        raise ValueError("bars must be in time order with no repeats")
    if any(bar.open <= 0 or bar.close <= 0 for bar in bars):
        raise ValueError("every bar needs a positive open and close")
    slip = settings.slippage_bps * BPS
    cash = settings.cash
    position: _Position | None = None
    pending: tuple[Side, str] | None = None
    trades: list[Trade] = []
    equity: list[EquityPoint] = []
    costs = Decimal(0)
    peak = settings.cash
    max_drawdown = Decimal(0)
    bars_held = 0

    for bar in bars:
        if pending is not None:
            side, reason = pending
            pending = None
            if side is Side.BUY:
                price = bar.open * (1 + slip)
                shares = int((cash / price).to_integral_value(rounding=ROUND_FLOOR))
                if shares > 0:
                    cash -= shares * price
                    costs += shares * bar.open * slip
                    position = _Position(shares, bar.timestamp, price, reason)
            elif position is not None:
                price = bar.open * (1 - slip)
                cash += position.shares * price
                costs += position.shares * bar.open * slip
                trades.append(_close(position, bar.timestamp, price, reason))
                position = None

        signal = strategy.on_bar(bar)
        if signal is not None:
            if signal.side is Side.BUY and position is None:
                pending = (Side.BUY, signal.reason)
            elif signal.side is Side.SELL and position is not None:
                pending = (Side.SELL, signal.reason)

        value = cash + (position.shares * bar.close if position else 0)
        equity.append(EquityPoint(bar.timestamp, value, settings.cash * bar.close / bars[0].open))
        bars_held += position is not None
        peak = max(peak, value)
        max_drawdown = max(max_drawdown, (peak - value) / peak)

    if position is not None:
        trades.append(_close(position, None, bars[-1].close, None))

    closed = [t for t in trades if not t.is_open]
    wins = sum(1 for t in closed if t.pnl > 0)
    final = equity[-1].equity if equity else settings.cash
    stats = Stats(
        start_equity=settings.cash,
        final_equity=final,
        total_return=final / settings.cash - 1,
        buy_hold_return=bars[-1].close / bars[0].open - 1 if bars else None,
        max_drawdown=max_drawdown,
        trades=len(closed),
        wins=wins,
        win_rate=Decimal(wins) / len(closed) if closed else None,
        avg_trade_return=sum((t.return_pct for t in closed), Decimal(0)) / len(closed) if closed else None,
        exposure=Decimal(bars_held) / len(bars) if bars else Decimal(0),
        costs=costs,
    )
    return BacktestResult(settings, trades, equity, stats)


def _close(position: _Position, exit_time: datetime | None, exit_price: Decimal, reason: str | None) -> Trade:
    pnl = (exit_price - position.entry_price) * position.shares
    return Trade(
        entry_time=position.entry_time,
        entry_price=position.entry_price,
        shares=position.shares,
        exit_time=exit_time,
        exit_price=exit_price if exit_time else None,
        pnl=pnl,
        return_pct=exit_price / position.entry_price - 1,
        entry_reason=position.reason,
        exit_reason=reason,
    )

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from quantforge.marketdata import CandleBuilder, DaySummary, MarketClock, MarketHub
from quantforge.orders import OrderManager
from quantforge.portfolio import AccountSnapshot
from quantforge.risk import RiskEngine
from quantforge.robot import Robot

from .history import BarHistory, bar_json

CENT = Decimal("0.01")


def _num(value: Decimal | int | None) -> str | None:
    return None if value is None else format(value, "f")


def _quote_price(value: Decimal) -> str | None:
    return _num(value) if value > 0 else None


def _time(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


@dataclass
class MarketService:
    hub: MarketHub
    feed: str
    symbols: list[str]
    days: dict[str, DaySummary] = field(default_factory=dict)
    clock: MarketClock | None = None
    candles: CandleBuilder | None = None
    history: BarHistory | None = None
    risk: RiskEngine = field(default_factory=RiskEngine)
    mode: str = "paper"
    account: AccountSnapshot | None = None
    account_error: str | None = None
    orders: OrderManager | None = None
    robot: Robot | None = None
    robot_unavailable: str | None = "The robot starts once the server has connected to Alpaca."

    def symbol_view(self, symbol: str, now: datetime) -> dict:
        state = self.hub.state.symbols.get(symbol)
        quote = state.quote if state else None
        trade = state.trade if state else None
        bar = state.bar if state else None
        day = self.days.get(symbol)

        last = trade.price if trade else bar.close if bar else None
        prev_close = day.prev_close if day else None
        change = last - prev_close if last is not None and prev_close else None
        change_pct = (change / prev_close * 100).quantize(CENT) if change is not None else None
        updated_at = max((e.timestamp for e in (quote, trade, bar) if e is not None), default=None)
        candle = self.candles.candle(symbol) if self.candles else None

        return {
            "symbol": symbol,
            "last": _num(last),
            "last_size": trade.size if trade else None,
            "bid": _quote_price(quote.bid) if quote else None,
            "bid_size": quote.bid_size if quote else None,
            "ask": _quote_price(quote.ask) if quote else None,
            "ask_size": quote.ask_size if quote else None,
            "spread": _num(quote.spread) if quote else None,
            "prev_close": _num(prev_close),
            "change": _num(change),
            "change_pct": _num(change_pct),
            "open": _num(day.open) if day else None,
            "high": _num(day.high) if day else None,
            "low": _num(day.low) if day else None,
            "volume": day.volume if day else None,
            "updated_at": _time(updated_at),
            "received_at": _time(state.last_received_at) if state else None,
            "stale": self.hub.state.is_stale(symbol, now),
            "candle": bar_json(candle) if candle else None,
        }

    def views(self, now: datetime) -> list[dict]:
        return [self.symbol_view(symbol, now) for symbol in self.symbols]

    def status(self) -> dict:
        clock = self.clock
        return {
            "stream": str(self.hub.source.status),
            "feed": self.feed,
            "market_open": clock.is_open if clock else None,
            "next_open": _time(clock.next_open) if clock else None,
            "next_close": _time(clock.next_close) if clock else None,
        }

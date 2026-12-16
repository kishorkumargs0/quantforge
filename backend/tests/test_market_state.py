from datetime import datetime, timedelta, timezone
from decimal import Decimal

from quantforge.marketdata.events import Quote
from quantforge.marketdata.state import MarketState

T0 = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)


def quote(bid: str, at: datetime, received: datetime | None = None) -> Quote:
    return Quote("AAPL", Decimal(bid), 1, Decimal(bid) + Decimal("0.02"), 1, at, received or at)


def make_state() -> MarketState:
    return MarketState(stale_after=timedelta(seconds=15))


def test_newer_quote_replaces_older():
    state = make_state()
    assert state.apply(quote("100", T0))
    assert state.apply(quote("101", T0 + timedelta(seconds=1)))
    assert state.symbols["AAPL"].quote.bid == Decimal("101")


def test_out_of_order_quote_is_dropped():
    state = make_state()
    state.apply(quote("101", T0 + timedelta(seconds=1)))
    assert not state.apply(quote("100", T0))
    assert state.symbols["AAPL"].quote.bid == Decimal("101")


def test_repeated_message_after_reconnect_is_dropped():
    state = make_state()
    state.apply(quote("100", T0))
    assert not state.apply(quote("100", T0, received=T0 + timedelta(seconds=5)))


def test_same_timestamp_with_new_price_is_kept():
    state = make_state()
    state.apply(quote("100", T0))
    assert state.apply(quote("100.01", T0))


def test_staleness():
    state = make_state()
    assert state.is_stale("AAPL", T0)
    state.apply(quote("100", T0))
    assert not state.is_stale("AAPL", T0 + timedelta(seconds=15))
    assert state.is_stale("AAPL", T0 + timedelta(seconds=16))

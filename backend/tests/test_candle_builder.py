from datetime import datetime, timedelta, timezone
from decimal import Decimal

from quantforge.marketdata import Bar, CandleBuilder, Quote, Trade

T0 = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)


def trade(price: str, size: int, seconds: float) -> Trade:
    at = T0 + timedelta(seconds=seconds)
    return Trade("AAPL", Decimal(price), size, at, at)


def test_trades_in_one_minute_build_a_single_candle():
    builder = CandleBuilder()
    builder.apply(trade("100", 10, 1))
    builder.apply(trade("101.5", 5, 20))
    builder.apply(trade("99.75", 7, 40))
    candle = builder.apply(trade("100.25", 3, 59.9))

    assert candle.timestamp == T0
    assert (candle.open, candle.high, candle.low, candle.close) == (Decimal("100"), Decimal("101.5"), Decimal("99.75"), Decimal("100.25"))
    assert candle.volume == 25
    assert builder.candle("AAPL") == candle


def test_a_trade_in_the_next_minute_starts_a_new_candle():
    builder = CandleBuilder()
    builder.apply(trade("100", 10, 30))
    candle = builder.apply(trade("102", 4, 61))
    assert candle.timestamp == T0 + timedelta(minutes=1)
    assert (candle.open, candle.close, candle.volume) == (Decimal("102"), Decimal("102"), 4)


def test_late_trades_from_a_finished_minute_are_ignored():
    builder = CandleBuilder()
    builder.apply(trade("102", 4, 61))
    assert builder.apply(trade("90", 100, 30)) is None
    assert builder.candle("AAPL").low == Decimal("102")


def test_the_official_minute_bar_replaces_the_one_built_from_trades():
    builder = CandleBuilder()
    builder.apply(trade("100", 10, 5))
    official = Bar("AAPL", Decimal("100"), Decimal("100.4"), Decimal("99.9"), Decimal("100.2"), 1500, T0, T0)
    assert builder.apply(official) == official
    assert builder.candle("AAPL").volume == 1500


def test_an_official_bar_older_than_the_current_candle_is_ignored():
    builder = CandleBuilder()
    builder.apply(trade("102", 4, 61))
    old = Bar("AAPL", Decimal("100"), Decimal("100"), Decimal("100"), Decimal("100"), 1, T0, T0)
    assert builder.apply(old) is None


def test_quotes_do_not_change_candles():
    builder = CandleBuilder()
    quote = Quote("AAPL", Decimal("100"), 1, Decimal("100.02"), 1, T0, T0)
    assert builder.apply(quote) is None
    assert builder.candle("AAPL") is None


def test_late_trades_do_not_change_the_official_bar_for_their_minute():
    builder = CandleBuilder()
    builder.apply(trade("100", 10, 5))
    official = Bar("AAPL", Decimal("100"), Decimal("100.5"), Decimal("99.5"), Decimal("100.2"), 40, T0, T0 + timedelta(minutes=1))
    builder.apply(official)

    assert builder.apply(trade("110", 500, 59)) is None
    assert builder.candle("AAPL") == official
    assert builder.apply(trade("101", 3, 61)).timestamp == T0 + timedelta(minutes=1)


def test_separate_prints_at_the_same_moment_all_count_through_the_hub():
    from quantforge.marketdata import MarketHub, MarketState, ReplaySource
    from quantforge.marketdata.events import parse_event

    hub = MarketHub(ReplaySource([]), MarketState(stale_after=timedelta(seconds=15)))
    builder = CandleBuilder()
    hub.add_listener(builder.apply)
    for trade_id in (1, 2, 3):
        hub.publish(parse_event({"T": "t", "S": "AAPL", "i": trade_id, "p": 100, "s": 100, "t": "2026-12-17T15:00:01Z"}, T0))
    hub.publish(parse_event({"T": "t", "S": "AAPL", "i": 3, "p": 100, "s": 100, "t": "2026-12-17T15:00:01Z"}, T0 + timedelta(seconds=30)))

    assert builder.candle("AAPL").volume == 300

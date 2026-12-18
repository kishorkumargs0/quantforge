import json
from datetime import datetime, timezone
from decimal import Decimal

from quantforge.marketdata.events import Bar, Quote, Trade, parse_event, parse_timestamp

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)


def test_quote_keeps_exact_decimal_prices():
    msg = {"T": "q", "S": "AAPL", "bp": Decimal("189.10"), "bs": 3, "ap": Decimal("189.13"), "as": 2,
           "bx": "V", "ax": "V", "c": ["R"], "t": "2026-12-15T14:59:59.123456789Z", "z": "C"}
    quote = parse_event(msg, NOW)
    assert isinstance(quote, Quote)
    assert quote.bid == Decimal("189.10")
    assert quote.spread == Decimal("0.03")
    assert quote.received_at == NOW


def test_trade():
    msg = {"T": "t", "S": "SPY", "i": 52983525029461, "x": "V", "p": Decimal("601.5"), "s": 100,
           "c": ["@"], "t": "2026-12-15T14:59:58Z", "z": "B"}
    trade = parse_event(msg, NOW)
    assert trade == Trade("SPY", Decimal("601.5"), 100, datetime(2026, 12, 15, 14, 59, 58, tzinfo=timezone.utc), NOW, id=52983525029461)


def test_minute_bar():
    msg = {"T": "b", "S": "NVDA", "o": Decimal("140"), "h": Decimal("141.2"), "l": Decimal("139.9"),
           "c": Decimal("140.8"), "v": 12500, "vw": Decimal("140.5"), "n": 310, "t": "2026-12-15T14:59:00Z"}
    bar = parse_event(msg, NOW)
    assert isinstance(bar, Bar)
    assert (bar.open, bar.high, bar.low, bar.close, bar.volume) == (140, Decimal("141.2"), Decimal("139.9"), Decimal("140.8"), 12500)


def test_nanosecond_timestamp_truncates_to_microseconds():
    assert parse_timestamp("2026-12-15T14:59:59.123456789Z").microsecond == 123456
    assert parse_timestamp("2026-12-15T14:59:59.5Z").microsecond == 500000


def test_control_messages_are_not_events():
    assert parse_event({"T": "subscription", "quotes": ["AAPL"]}, NOW) is None
    assert parse_event({"T": "success", "msg": "authenticated"}, NOW) is None


def test_whole_dollar_prices_from_json_are_still_decimal():
    raw = '{"T": "t", "S": "AAPL", "p": 190, "s": 1, "t": "2026-12-15T14:59:58Z"}'
    trade = parse_event(json.loads(raw, parse_float=Decimal), NOW)
    assert isinstance(trade.price, Decimal) and trade.price == Decimal("190")


def test_spread_is_unknown_when_one_side_of_the_quote_is_empty():
    msg = {"T": "q", "S": "AAPL", "bp": Decimal("189.99"), "bs": 1, "ap": 0, "as": 0, "t": "2026-12-15T14:59:59Z"}
    assert parse_event(msg, NOW).spread is None

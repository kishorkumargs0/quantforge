from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quantforge.marketdata import Bar
from quantforge.strategy import (
    MovingAverageCrossover,
    RollingWindow,
    Side,
    StrategyError,
    ZScoreMeanReversion,
    build_strategy,
    describe,
    long_only,
    run_strategy,
)

T0 = datetime(2026, 12, 17, 14, 30, tzinfo=timezone.utc)


def bars(closes, symbol="AAPL", start=0):
    out = []
    for i, close in enumerate(closes, start):
        price = Decimal(str(close))
        at = T0 + timedelta(minutes=i)
        out.append(Bar(symbol, price, price, price, price, 100, at, at))
    return out


def minute(n: int) -> datetime:
    return T0 + timedelta(minutes=n)


def test_rolling_window_mean_and_stdev_use_only_the_last_values():
    window = RollingWindow(3)
    for value in ("1", "2", "3", "10"):
        window.push(Decimal(value))
    assert window.mean() == Decimal("5")
    assert window.stdev() == (Decimal(38) / 3).sqrt()


def test_rolling_window_mean_does_not_drift_after_a_huge_value_leaves():
    window = RollingWindow(3)
    for value in ("1e30", "1", "2", "3"):
        window.push(Decimal(value))
    assert window.mean() == Decimal("2")


def test_rolling_window_is_empty_until_full():
    window = RollingWindow(2)
    window.push(Decimal("1"))
    assert (window.ready, window.mean(), window.stdev()) == (False, None, None)


def test_crossover_buys_when_fast_crosses_above_slow_and_sells_on_the_way_back():
    signals = run_strategy(MovingAverageCrossover(fast=2, slow=3), bars([10, 9, 8, 7, 9, 12, 8, 5]))

    assert [(s.side, s.timestamp, s.price) for s in signals] == [
        (Side.BUY, minute(5), Decimal("12")),
        (Side.SELL, minute(7), Decimal("5")),
    ]
    assert [s.reason for s in signals] == ["MA 2 crossed above MA 3", "MA 2 crossed below MA 3"]
    assert {s.strategy for s in signals} == {"sma_cross"}


def test_crossover_needs_a_full_slow_window_and_a_real_cross():
    assert run_strategy(MovingAverageCrossover(fast=2, slow=3), bars([1, 2, 3, 4, 5, 6])) == []


def test_crossover_waits_through_a_tie_for_the_real_cross():
    signals = run_strategy(MovingAverageCrossover(fast=2, slow=3), bars([10, 9, 8, 7, 9, 12]))
    assert [(s.side, s.timestamp) for s in signals] == [(Side.BUY, minute(5))]


def test_strategies_keep_each_symbol_separate():
    strategy = MovingAverageCrossover(fast=2, slow=3)
    mixed = [b for pair in zip(bars([10, 9, 8, 7, 9, 12]), bars([1, 1, 1, 1, 1, 1], "SPY")) for b in pair]
    assert [(s.symbol, s.side) for s in run_strategy(strategy, mixed)] == [("AAPL", Side.BUY)]


def test_old_and_repeated_bars_are_ignored():
    series = bars([10, 9, 8, 7, 9, 12])
    replayed = series[:5] + [series[1], series[4]] + series[5:]
    signals = run_strategy(MovingAverageCrossover(fast=2, slow=3), replayed)
    assert [(s.side, s.timestamp) for s in signals] == [(Side.BUY, minute(5))]


def test_mean_reversion_buys_a_sharp_drop_and_sells_back_at_the_average():
    strategy = ZScoreMeanReversion(lookback=5, entry=Decimal("-1.5"), exit=Decimal("0"))
    signals = run_strategy(strategy, bars([100, 101, 100, 101, 100, 101, 94, 99, 101, 103]))

    assert [(s.side, s.timestamp) for s in signals] == [(Side.SELL, minute(5)), (Side.BUY, minute(6)), (Side.SELL, minute(7))]
    assert signals[1].reason == "Price fell 2.0 standard deviations below its 5-bar average"
    assert signals[2].reason == "Price returned to its 5-bar average"
    assert [(s.side, s.timestamp) for s in long_only(signals)] == [(Side.BUY, minute(6)), (Side.SELL, minute(7))]


def test_mean_reversion_fires_when_z_lands_exactly_on_the_line():
    strategy = ZScoreMeanReversion(lookback=2, entry=Decimal("-1"), exit=Decimal("0.5"))
    signals = run_strategy(strategy, bars([10, 12, 11, 12]))
    assert [(s.side, s.timestamp) for s in signals] == [(Side.BUY, minute(2)), (Side.SELL, minute(3))]


def test_mean_reversion_skips_flat_prices():
    assert run_strategy(ZScoreMeanReversion(lookback=5), bars([5, 5, 5, 5, 5, 5, 5])) == []


def test_long_only_never_sells_what_it_does_not_hold_or_buys_twice():
    signals = run_strategy(MovingAverageCrossover(fast=1, slow=2), bars([5, 4, 3, 4, 3, 4, 5, 4]))
    doubled = [signals[1]] + [signals[0], signals[0]] + signals[1:]
    assert [(s.side, s.timestamp) for s in long_only(doubled)] == [
        (Side.BUY, minute(3)),
        (Side.SELL, minute(4)),
        (Side.BUY, minute(5)),
        (Side.SELL, minute(7)),
    ]


def test_long_only_tracks_symbols_separately():
    a = run_strategy(MovingAverageCrossover(fast=1, slow=2), bars([3, 2, 3, 2]))
    b = run_strategy(MovingAverageCrossover(fast=1, slow=2), bars([3, 2, 3, 2], "SPY"))
    taken = long_only(sorted(a + b, key=lambda s: (s.timestamp, s.symbol)))
    assert [(s.symbol, s.side) for s in taken] == [("AAPL", Side.BUY), ("SPY", Side.BUY), ("AAPL", Side.SELL), ("SPY", Side.SELL)]


def test_registry_builds_strategies_from_query_strings():
    strategy = build_strategy("zscore", lookback="30", entry="-2.5")
    assert (strategy.lookback, strategy.entry, strategy.exit) == (30, Decimal("-2.5"), Decimal("0"))
    assert build_strategy("sma_cross").warmup == 50


def test_registry_describes_every_strategy_with_its_defaults():
    names = {entry["name"]: entry["params"] for entry in describe()}
    assert names == {"sma_cross": {"fast": "20", "slow": "50"}, "zscore": {"lookback": "20", "entry": "-2", "exit": "0"}}


@pytest.mark.parametrize(
    ("name", "params", "message"),
    [
        ("momentum", {}, "is not a strategy"),
        ("sma_cross", {"speed": "3"}, "no parameter speed"),
        ("sma_cross", {"fast": "2.5"}, "whole number"),
        ("sma_cross", {"fast": "60"}, "shorter than slow"),
        ("zscore", {"entry": "nan"}, "a number"),
        ("zscore", {"entry": "abc"}, "a number"),
        ("zscore", {"entry": "1"}, "below exit"),
        ("zscore", {"lookback": "3"}, "stays between -1.41 and 1.41"),
        ("zscore", {"lookback": "1"}, "between 2 and 10000"),
        ("sma_cross", {"slow": "10001"}, "at most 10000"),
        ("sma_cross", {"name": "zscore"}, "no parameter name"),
    ],
)
def test_registry_rejects_bad_requests(name, params, message):
    with pytest.raises(StrategyError, match=message):
        build_strategy(name, **params)

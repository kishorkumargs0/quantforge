from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quantforge.backtest import BacktestSettings, run_backtest
from quantforge.marketdata import Bar
from quantforge.strategy import MovingAverageCrossover, Side, Signal

T0 = datetime(2026, 12, 17, 14, 30, tzinfo=timezone.utc)
D = Decimal
BUY, SELL = Side.BUY, Side.SELL


def at(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def bars(*prices, symbol="AAPL"):
    out = []
    for i, (o, c) in enumerate(prices):
        o, c = D(str(o)), D(str(c))
        out.append(Bar(symbol, o, max(o, c), min(o, c), c, 100, at(i), at(i)))
    return out


class Scripted:
    name = "scripted"
    warmup = 0

    def __init__(self, plan: dict[int, Side]):
        self.plan = plan
        self.seen = -1

    def on_bar(self, bar: Bar) -> Signal | None:
        self.seen += 1
        side = self.plan.get(self.seen)
        return Signal(bar.symbol, side, bar.close, bar.timestamp, self.name, f"{side} on bar {self.seen}") if side else None


NO_SLIP = BacktestSettings(cash=D("1000"), slippage_bps=D("0"))


def test_fills_at_the_next_bar_open_with_whole_shares():
    series = bars((10, 10), (11, 12), (12, 13), (14, 15))
    result = run_backtest(Scripted({0: BUY, 2: SELL}), series, NO_SLIP)

    [trade] = result.trades
    assert (trade.entry_time, trade.entry_price, trade.shares) == (at(1), D("11"), 90)
    assert (trade.exit_time, trade.exit_price, trade.pnl) == (at(3), D("14"), D("270"))
    assert (trade.entry_reason, trade.exit_reason) == ("buy on bar 0", "sell on bar 2")
    assert [p.equity for p in result.equity] == [D("1000"), D("1090"), D("1180"), D("1270")]

    stats = result.stats
    assert (stats.final_equity, stats.total_return, stats.buy_hold_return) == (D("1270"), D("0.27"), D("0.5"))
    assert (stats.trades, stats.wins, stats.win_rate, stats.exposure, stats.max_drawdown) == (1, 1, D("1"), D("0.5"), D("0"))
    assert stats.avg_trade_return == D(14) / D(11) - 1


def test_slippage_makes_buys_dearer_and_sells_cheaper():
    series = bars((10, 10), (11, 12), (12, 13), (14, 15))
    result = run_backtest(Scripted({0: BUY, 2: SELL}), series, BacktestSettings(cash=D("1000"), slippage_bps=D("100")))

    [trade] = result.trades
    assert (trade.entry_price, trade.shares, trade.exit_price) == (D("11.11"), 90, D("13.86"))
    assert result.stats.final_equity == D("1247.5")
    assert result.stats.costs == D("22.5")


def test_a_signal_on_the_last_bar_never_fills_and_open_positions_are_marked_to_market():
    series = bars((10, 10), (10, 12), (12, 11))
    result = run_backtest(Scripted({0: BUY, 2: SELL}), series, NO_SLIP)

    [trade] = result.trades
    assert trade.is_open and trade.exit_price is None and trade.exit_reason is None
    assert trade.pnl == D("100")
    assert (result.stats.trades, result.stats.win_rate, result.stats.avg_trade_return) == (0, None, None)
    assert result.stats.final_equity == D("1100")


def test_max_drawdown_is_the_worst_fall_from_a_peak():
    series = bars((10, 10), (10, 20), (20, 10), (10, 15))
    result = run_backtest(Scripted({0: BUY}), series, NO_SLIP)
    assert [p.equity for p in result.equity] == [D("1000"), D("2000"), D("1000"), D("1500")]
    assert result.stats.max_drawdown == D("0.5")
    assert [p.hold for p in result.equity] == [D("1000"), D("2000"), D("1000"), D("1500")]


def test_ignores_sells_while_flat_and_buys_while_holding():
    series = bars((10, 10), (10, 10), (10, 10), (10, 10), (12, 12))
    result = run_backtest(Scripted({0: SELL, 1: BUY, 2: BUY, 3: SELL}), series, NO_SLIP)
    assert [(t.entry_time, t.exit_time) for t in result.trades] == [(at(2), at(4))]


def test_a_buy_that_cannot_afford_one_share_is_skipped():
    series = bars((10, 10), (2000, 2000), (2000, 2000), (2000, 2000))
    result = run_backtest(Scripted({0: BUY, 2: SELL}), series, NO_SLIP)
    assert result.trades == []
    assert result.stats.final_equity == D("1000")


def test_uses_a_real_strategy_without_looking_ahead():
    closes = [10, 9, 8, 7, 9, 12, 8, 5, 4.5]
    series = bars(*[(c, c) for c in closes])
    result = run_backtest(MovingAverageCrossover(fast=2, slow=3), series, NO_SLIP)

    [trade] = result.trades
    assert (trade.entry_time, trade.entry_price) == (at(6), D("8"))
    assert (trade.exit_time, trade.exit_price) == (at(8), D("4.5"))
    assert trade.entry_reason == "MA 2 crossed above MA 3"


def test_empty_history_returns_the_starting_cash():
    result = run_backtest(Scripted({}), [], NO_SLIP)
    assert (result.trades, result.equity, result.stats.final_equity, result.stats.buy_hold_return) == ([], [], D("1000"), None)


def test_rejects_more_than_one_symbol():
    with pytest.raises(ValueError, match="one symbol"):
        run_backtest(Scripted({}), bars((1, 1)) + bars((1, 1), symbol="SPY"), NO_SLIP)


@pytest.mark.parametrize(
    ("cash", "slippage", "message"),
    [
        ("0", "5", "cash"),
        ("0.5", "5", "cash"),
        ("NaN", "5", "cash"),
        ("2000000000", "5", "cash"),
        ("1000", "-1", "slippage"),
        ("1000", "501", "slippage"),
    ],
)
def test_rejects_bad_settings(cash, slippage, message):
    with pytest.raises(ValueError, match=message):
        BacktestSettings(cash=D(cash), slippage_bps=D(slippage))


def test_settings_are_rounded_to_cents_and_hundredths_of_a_basis_point():
    settings = BacktestSettings(cash=D("1000.005"), slippage_bps=D("1e-99999999"))
    assert (settings.cash, settings.slippage_bps) == (D("1000.00"), D("0.00"))


@pytest.mark.parametrize("order", [[0, 2, 1], [0, 1, 1]])
def test_rejects_bars_out_of_time_order(order):
    series = bars((10, 10), (10, 10), (10, 10))
    with pytest.raises(ValueError, match="time order"):
        run_backtest(Scripted({}), [series[i] for i in order], NO_SLIP)


def test_rejects_bars_without_a_positive_price():
    with pytest.raises(ValueError, match="positive"):
        run_backtest(Scripted({}), bars((0, 10), (10, 10)), NO_SLIP)

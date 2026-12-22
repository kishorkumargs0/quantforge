from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quantforge.portfolio import AccountSnapshot, Position
from quantforge.risk import OrderRequest, RejectReason, RiskEngine, RiskLimits
from quantforge.strategy import Side

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
D = Decimal


def account(equity="100000", cash="50000", last="100000", blocked=False, **held) -> AccountSnapshot:
    positions = {s: Position(s, D(v) / 100, D(v), D("100"), D(0)) for s, v in held.items()}
    return AccountSnapshot(D(equity), D(cash), D(last), blocked, NOW, positions)


def buy(symbol, qty, price="100"):
    return OrderRequest(symbol, Side.BUY, qty, D(price))


def sell(symbol, qty, price="100"):
    return OrderRequest(symbol, Side.SELL, qty, D(price))


def reasons(decision):
    return [r.reason for r in decision.rejections]


BASE = account(AAPL="8000", MSFT="30000")


def test_approves_an_order_inside_every_limit():
    decision = RiskEngine().check(buy("NVDA", 10), BASE, stale=False)
    assert decision.approved and decision.rejections == ()


@pytest.mark.parametrize(
    ("order", "snapshot", "expected"),
    [
        (buy("NVDA", 51), BASE, [RejectReason.MAX_ORDER_VALUE]),
        (buy("AAPL", 21), BASE, [RejectReason.MAX_POSITION]),
        (buy("NVDA", 21), account(AAPL="24000", MSFT="24000"), [RejectReason.MAX_EXPOSURE]),
        (buy("QQQ", 1), account(AAPL="1", MSFT="1", AMD="1", TSLA="1", SPY="1"), [RejectReason.MAX_POSITIONS]),
        (buy("NVDA", 10), account(cash="999.99"), [RejectReason.INSUFFICIENT_CASH]),
        (sell("AAPL", 81), BASE, [RejectReason.NOT_HELD]),
        (sell("NVDA", 1), BASE, [RejectReason.NOT_HELD]),
        (buy("NVDA", 0), BASE, [RejectReason.INVALID_ORDER]),
        (buy("NVDA", 1, "0"), BASE, [RejectReason.INVALID_ORDER]),
        (buy("NVDA", 1), None, [RejectReason.NO_ACCOUNT]),
        (sell("AAPL", 1), account(blocked=True, AAPL="8000"), [RejectReason.ACCOUNT_BLOCKED]),
    ],
)
def test_rejects_each_limit_on_its_own(order, snapshot, expected):
    assert reasons(RiskEngine().check(order, snapshot, stale=False)) == expected


def test_limits_are_inclusive_at_the_boundary():
    engine = RiskEngine()
    assert engine.check(buy("NVDA", 50), BASE, stale=False).approved
    assert engine.check(buy("AAPL", 20), BASE, stale=False).approved
    assert engine.check(sell("AAPL", 80), BASE, stale=False).approved
    assert engine.check(buy("NVDA", 10), account(cash="1000"), stale=False).approved


def test_reports_every_broken_limit_at_once():
    decision = RiskEngine().check(buy("AAPL", 200), account(cash="1000", AAPL="8000", MSFT="40000"), stale=False)
    assert reasons(decision) == [
        RejectReason.MAX_ORDER_VALUE,
        RejectReason.MAX_POSITION,
        RejectReason.MAX_EXPOSURE,
        RejectReason.INSUFFICIENT_CASH,
    ]
    assert decision.rejections[0].message == "$20,000.00 is over the $5,000.00 limit per order."


def test_daily_loss_stop_blocks_buys_but_not_sells():
    engine = RiskEngine()
    down = account(equity="98000", last="100000", AAPL="8000")
    assert reasons(engine.check(buy("NVDA", 1), down, stale=False)) == [RejectReason.DAILY_LOSS]
    assert engine.check(sell("AAPL", 10), down, stale=False).approved
    assert engine.check(buy("NVDA", 1), account(equity="98001", last="100000"), stale=False).approved
    assert "down 2% today" in engine.check(buy("NVDA", 1), down, stale=False).rejections[0].message


def test_emergency_stop_blocks_everything_until_turned_off():
    engine = RiskEngine()
    engine.set_emergency_stop(True, NOW)
    assert engine.stopped_at == NOW
    assert reasons(engine.check(buy("NVDA", 1), BASE, stale=False)) == [RejectReason.EMERGENCY_STOP]
    assert reasons(engine.check(sell("AAPL", 1), BASE, stale=False)) == [RejectReason.EMERGENCY_STOP]
    assert engine.max_buy_shares("NVDA", D("100"), BASE) == 0

    engine.set_emergency_stop(True, datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc))
    assert engine.stopped_at == NOW
    engine.set_emergency_stop(False, NOW)
    assert (engine.emergency_stop, engine.stopped_at) == (False, None)
    assert engine.check(buy("NVDA", 1), BASE, stale=False).approved


def test_stale_prices_block_both_sides():
    engine = RiskEngine()
    assert reasons(engine.check(buy("NVDA", 1), BASE, stale=True)) == [RejectReason.STALE_DATA]
    assert reasons(engine.check(sell("AAPL", 1), BASE, stale=True)) == [RejectReason.STALE_DATA]


def test_max_buy_shares_takes_the_tightest_limit():
    engine = RiskEngine()
    assert engine.max_buy_shares("NVDA", D("100"), BASE) == 50
    assert engine.max_buy_shares("AAPL", D("100"), BASE) == 20
    assert engine.max_buy_shares("NVDA", D("100"), account(cash="730")) == 7
    assert engine.max_buy_shares("QQQ", D("100"), account(AAPL="1", MSFT="1", AMD="1", TSLA="1", SPY="1")) == 0
    assert engine.max_buy_shares("NVDA", D("100"), account(equity="97000", last="100000")) == 0
    assert engine.max_buy_shares("NVDA", D("100"), None) == 0
    assert engine.max_buy_shares("AAPL", D("100"), account(AAPL="12000")) == 0


@pytest.mark.parametrize("price", ["0.37", "13.01", "99.99", "189.12", "601.5", "4999.99", "5000.01"])
@pytest.mark.parametrize("snapshot", [BASE, account(cash="2500"), account(AAPL="9500"), account(AAPL="9000", MSFT="40000")])
def test_the_largest_allowed_buy_passes_and_one_more_share_fails(price, snapshot):
    engine = RiskEngine()
    for symbol in ("AAPL", "NVDA"):
        shares = engine.max_buy_shares(symbol, D(price), snapshot)
        if shares:
            assert engine.check(buy(symbol, shares, price), snapshot, stale=False).approved
        assert not engine.check(buy(symbol, shares + 1, price), snapshot, stale=False).approved


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_order_value": D("0")},
        {"max_position_pct": D("0")},
        {"max_exposure_pct": D("1.5")},
        {"daily_loss_pct": D("-0.01")},
        {"max_positions": 0},
        {"max_position_pct": D("0.6"), "max_exposure_pct": D("0.5")},
    ],
)
def test_rejects_nonsense_limits(kwargs):
    with pytest.raises(ValueError):
        RiskLimits(**kwargs)


def test_symbols_are_matched_whatever_their_case():
    assert reasons(RiskEngine().check(buy(" aapl", 21), BASE, stale=False)) == [RejectReason.MAX_POSITION]
    assert RiskEngine().max_buy_shares("aapl", D("100"), BASE) == 20


@pytest.mark.parametrize("qty", [True, D("0.5"), 1.5, -3])
def test_share_counts_must_be_positive_whole_numbers(qty):
    assert reasons(RiskEngine().check(OrderRequest("NVDA", Side.BUY, qty, D("100")), BASE, stale=False)) == [RejectReason.INVALID_ORDER]


@pytest.mark.parametrize("price", [D("NaN"), D("Infinity"), D("-1"), 100])
def test_prices_must_be_finite_positive_decimals(price):
    assert reasons(RiskEngine().check(OrderRequest("NVDA", Side.BUY, 1, price), BASE, stale=False)) == [RejectReason.INVALID_ORDER]


def test_a_short_position_blocks_trading_until_it_is_closed():
    shorted = AccountSnapshot(D("100000"), D("50000"), D("100000"), False, NOW, {"TSLA": Position("TSLA", D("-10"), D("-4000"), D("400"), D(0))})
    engine = RiskEngine()
    assert reasons(engine.check(buy("NVDA", 1), shorted, stale=False)) == [RejectReason.SHORT_POSITION]
    assert "short TSLA" in engine.blocks(shorted)[0].message
    assert engine.max_buy_shares("NVDA", D("100"), shorted) == 0


def test_an_old_account_snapshot_blocks_orders_when_the_time_is_known():
    engine = RiskEngine()
    assert engine.check(buy("NVDA", 1), BASE, stale=False, now=NOW + timedelta(seconds=60)).approved
    late = engine.check(buy("NVDA", 1), BASE, stale=False, now=NOW + timedelta(seconds=61))
    assert reasons(late) == [RejectReason.NO_ACCOUNT]
    assert engine.max_buy_shares("NVDA", D("100"), BASE, NOW + timedelta(minutes=5)) == 0


def test_the_emergency_stop_survives_a_restart(tmp_path):
    path = tmp_path / "state" / "risk.json"
    RiskEngine(state_file=path).set_emergency_stop(True, NOW)

    restarted = RiskEngine(state_file=path)
    assert (restarted.emergency_stop, restarted.stopped_at) == (True, NOW)

    restarted.set_emergency_stop(False, NOW)
    assert RiskEngine(state_file=path).emergency_stop is False
    assert not path.with_suffix(".tmp").exists()


@pytest.mark.parametrize("contents", ["{not json", '{"emergency_stop": "no"}', "[]", '{"emergency_stop": true, "since": "garbage"}'])
def test_an_unreadable_saved_state_starts_with_the_stop_on(tmp_path, contents):
    path = tmp_path / "risk.json"
    path.write_text(contents)
    assert RiskEngine(state_file=path).emergency_stop is True


def test_no_saved_state_starts_with_the_stop_off(tmp_path):
    assert RiskEngine(state_file=tmp_path / "missing.json").emergency_stop is False


def test_infinite_limits_are_rejected():
    with pytest.raises(ValueError):
        RiskLimits(max_order_value=D("Infinity"))

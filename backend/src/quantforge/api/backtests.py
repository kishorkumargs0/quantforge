from decimal import Decimal

from quantforge.backtest import BacktestResult, Trade

CENT = Decimal("0.01")
RATIO = Decimal("0.000001")
TICK = Decimal("0.0001")


def _money(value: Decimal) -> str:
    return format(value.quantize(CENT) + 0, "f")


def _price(value: Decimal) -> str:
    return format(value.quantize(TICK).normalize(), "f")


def _ratio(value: Decimal | None) -> str | None:
    return None if value is None else format(value.quantize(RATIO), "f")


def _trade(trade: Trade) -> dict:
    return {
        "entry_t": trade.entry_time.isoformat(),
        "entry_price": _price(trade.entry_price),
        "shares": trade.shares,
        "exit_t": trade.exit_time.isoformat() if trade.exit_time else None,
        "exit_price": _price(trade.exit_price) if trade.exit_price is not None else None,
        "pnl": _money(trade.pnl),
        "return_pct": _ratio(trade.return_pct),
        "entry_reason": trade.entry_reason,
        "exit_reason": trade.exit_reason,
        "open": trade.is_open,
    }


def backtest_json(result: BacktestResult) -> dict:
    stats = result.stats
    return {
        "settings": {"cash": _money(result.settings.cash), "slippage_bps": _price(result.settings.slippage_bps)},
        "stats": {
            "start_equity": _money(stats.start_equity),
            "final_equity": _money(stats.final_equity),
            "total_return": _ratio(stats.total_return),
            "buy_hold_return": _ratio(stats.buy_hold_return),
            "max_drawdown": _ratio(stats.max_drawdown),
            "trades": stats.trades,
            "wins": stats.wins,
            "win_rate": _ratio(stats.win_rate),
            "avg_trade_return": _ratio(stats.avg_trade_return),
            "exposure": _ratio(stats.exposure),
            "costs": _money(stats.costs),
        },
        "equity": [{"t": p.timestamp.isoformat(), "v": _money(p.equity), "hold": _money(p.hold)} for p in result.equity],
        "trades": [_trade(t) for t in result.trades],
    }

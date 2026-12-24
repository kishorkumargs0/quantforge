import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal

import httpx

from quantforge.portfolio import AccountSnapshot, AlpacaPortfolio
from quantforge.risk import ACCOUNT_MAX_AGE, NOTHING_PENDING, RiskEngine

log = logging.getLogger(__name__)

CENT = Decimal("0.01")
RATIO = Decimal("0.000001")


def _money(value: Decimal) -> str:
    return format(value.quantize(CENT) + 0, "f")


def _ratio(value: Decimal) -> str:
    return format(value.quantize(RATIO) + 0, "f")


def fresh_account(account: AccountSnapshot | None, now: datetime) -> AccountSnapshot | None:
    if account is None or now - account.fetched_at > ACCOUNT_MAX_AGE:
        return None
    return account


async def refresh_account(service, portfolio: AlpacaPortfolio, interval: float) -> None:
    while True:
        try:
            service.account = await portfolio.snapshot()
            service.account_error = None
        except httpx.HTTPStatusError as e:
            service.account_error = f"Alpaca returned {e.response.status_code} for the account."
            log.warning("account refresh failed: %s", e)
        except httpx.HTTPError as e:
            service.account_error = "Could not reach Alpaca for the account."
            log.warning("account refresh failed: %s", e)
        except Exception as e:
            service.account_error = "Alpaca sent account data that could not be read."
            log.warning("account refresh failed: %r", e)
        await asyncio.sleep(interval)


def last_price(service, symbol: str) -> Decimal | None:
    state = service.hub.state.symbols.get(symbol)
    if state is None:
        return None
    if state.trade is not None:
        return state.trade.price
    return state.bar.close if state.bar is not None else None


def risk_json(service, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    engine: RiskEngine = service.risk
    limits = engine.limits
    account = fresh_account(service.account, now)

    max_buy = {}
    for symbol in service.symbols:
        price = last_price(service, symbol)
        if price is None or service.hub.state.is_stale(symbol, now):
            max_buy[symbol] = None
            continue
        pending = service.orders.pending(account) if service.orders else NOTHING_PENDING
        shares = engine.max_buy_shares(symbol, price, account, now, pending)
        max_buy[symbol] = {"shares": shares, "price": format(price, "f"), "value": _money(shares * price)}

    return {
        "mode": service.mode,
        "emergency_stop": {"active": engine.emergency_stop, "since": engine.stopped_at.isoformat() if engine.stopped_at else None},
        "limits": {
            "max_order_value": _money(limits.max_order_value),
            "max_position_pct": _ratio(limits.max_position_pct),
            "max_exposure_pct": _ratio(limits.max_exposure_pct),
            "daily_loss_pct": _ratio(limits.daily_loss_pct),
            "max_positions": limits.max_positions,
        },
        "account": None
        if account is None
        else {
            "equity": _money(account.equity),
            "cash": _money(account.cash),
            "last_equity": _money(account.last_equity),
            "day_change": _money(account.day_change),
            "day_change_pct": _ratio(account.day_change_pct),
            "exposure": _money(account.exposure),
            "exposure_pct": _ratio(account.exposure_pct),
            "positions": len(account.positions),
            "trading_blocked": account.trading_blocked,
            "updated_at": account.fetched_at.isoformat(),
        },
        "account_error": service.account_error,
        "buy_blocks": [{"reason": r.reason.value, "message": r.message} for r in engine.buy_blocks(account, now)],
        "max_buy": max_buy,
    }

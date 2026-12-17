from datetime import datetime, timezone
from decimal import Decimal

from quantforge.marketdata import ReplaySource, StreamStatus, Trade

T0 = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)


async def test_yields_events_in_order_and_reports_status():
    trades = [Trade("AAPL", Decimal(p), 1, T0, T0) for p in ("1", "2", "3")]
    source = ReplaySource(trades)
    assert source.status is StreamStatus.DISCONNECTED

    seen = []
    async for event in source.events():
        assert source.status is StreamStatus.LIVE
        seen.append(event)

    assert seen == trades
    assert source.status is StreamStatus.STOPPED

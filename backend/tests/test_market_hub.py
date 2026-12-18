from datetime import datetime, timedelta, timezone
from decimal import Decimal

from quantforge.marketdata import MarketHub, MarketState, Quote, ReplaySource

T0 = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)


def quote(symbol: str, bid: str, seconds: int = 0) -> Quote:
    at = T0 + timedelta(seconds=seconds)
    return Quote(symbol, Decimal(bid), 1, Decimal(bid) + Decimal("0.01"), 1, at, at)


def make_hub(events=(), queue_size: int = 1024) -> MarketHub:
    return MarketHub(ReplaySource(events), MarketState(stale_after=timedelta(seconds=15)), queue_size=queue_size)


def test_publish_updates_state_and_every_subscriber():
    hub = make_hub()
    with hub.subscribe() as a, hub.subscribe() as b:
        assert hub.publish(quote("AAPL", "100"))
        assert [e.bid for e in a.drain()] == [Decimal("100")]
        assert [e.bid for e in b.drain()] == [Decimal("100")]
    assert hub.state.symbols["AAPL"].quote.bid == Decimal("100")


def test_rejected_events_are_not_sent_to_subscribers():
    hub = make_hub()
    with hub.subscribe() as sub:
        hub.publish(quote("AAPL", "101", seconds=1))
        assert not hub.publish(quote("AAPL", "100", seconds=0))
        assert len(sub.drain()) == 1


def test_slow_subscriber_keeps_newest_events_and_is_marked_lagged():
    hub = make_hub(queue_size=2)
    with hub.subscribe() as sub:
        for i in range(5):
            hub.publish(quote("AAPL", str(100 + i), seconds=i))
        assert sub.lagged
        assert [e.bid for e in sub.drain()] == [Decimal("103"), Decimal("104")]


def test_leaving_the_context_unsubscribes():
    hub = make_hub()
    with hub.subscribe():
        assert hub.subscriber_count == 1
    assert hub.subscriber_count == 0


async def test_run_applies_every_event_from_the_source():
    hub = make_hub([quote("AAPL", "100"), quote("SPY", "600")])
    await hub.run()
    assert set(hub.state.symbols) == {"AAPL", "SPY"}


def test_a_failing_listener_does_not_stop_other_listeners_or_subscribers():
    hub = make_hub()
    seen = []

    def broken(event):
        raise RuntimeError("boom")

    hub.add_listener(broken)
    hub.add_listener(seen.append)
    with hub.subscribe() as sub:
        assert hub.publish(quote("AAPL", "100"))
        assert len(sub.drain()) == 1
    assert len(seen) == 1

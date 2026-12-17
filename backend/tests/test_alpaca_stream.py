import asyncio
import json
from http import HTTPStatus

import pytest
from websockets.asyncio.server import serve

from quantforge.marketdata import AlpacaStream, Backoff, Quote, StreamError, StreamStatus

QUOTE = {"T": "q", "S": "AAPL", "bp": 189.10, "bs": 1, "ap": 189.12, "as": 1, "t": "2026-12-15T15:00:00Z"}


class FakeAlpaca:

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.connections = 0
        self.auths = []
        self.subscribes = []

    async def handler(self, ws):
        script = self.scripts[self.connections]
        self.connections += 1
        await ws.send(json.dumps([{"T": "success", "msg": "connected"}]))
        for step in script:
            if step == "handshake":
                self.auths.append(json.loads(await ws.recv()))
                await ws.send(json.dumps([{"T": "success", "msg": "authenticated"}]))
                self.subscribes.append(json.loads(await ws.recv()))
                await ws.send(json.dumps([{"T": "subscription", "quotes": ["AAPL"]}]))
            elif step == "drop":
                await ws.close()
                return
            else:
                await ws.send(json.dumps([step]))
        await ws.wait_closed()


async def collect(server: FakeAlpaca, count: int, **kwargs) -> tuple[list, AlpacaStream]:
    async with serve(server.handler, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        stream = AlpacaStream(f"ws://127.0.0.1:{port}", "key", "secret", ["AAPL"],
                              backoff=Backoff(rng=lambda: 0.0), **kwargs)
        events = []
        async for event in stream.events():
            events.append(event)
            if len(events) == count:
                break
        return events, stream


async def test_authenticates_subscribes_and_streams_quotes():
    server = FakeAlpaca(["handshake", QUOTE])
    events, stream = await collect(server, 1)
    assert isinstance(events[0], Quote)
    assert server.auths == [{"action": "auth", "key": "key", "secret": "secret"}]
    assert server.subscribes[0]["quotes"] == ["AAPL"]
    assert stream.status is StreamStatus.LIVE


async def test_reconnects_and_restores_subscriptions_after_a_drop():
    server = FakeAlpaca(["handshake", QUOTE, "drop"], ["handshake", QUOTE])
    events, _ = await collect(server, 2)
    assert len(events) == 2
    assert server.connections == 2
    assert [s["quotes"] for s in server.subscribes] == [["AAPL"], ["AAPL"]]


async def test_connection_limit_error_is_retried():
    limit = {"T": "error", "code": 406, "msg": "connection limit exceeded"}
    server = FakeAlpaca(["handshake", limit], ["handshake", QUOTE])
    events, _ = await collect(server, 1)
    assert server.connections == 2
    assert isinstance(events[0], Quote)


async def test_bad_credentials_stop_the_stream():
    server = FakeAlpaca([{"T": "error", "code": 402, "msg": "auth failed"}])
    with pytest.raises(StreamError) as exc:
        await collect(server, 1)
    assert exc.value.code == 402
    assert server.connections == 1


async def test_server_that_never_answers_times_out_and_retries():
    server = FakeAlpaca([], ["handshake", QUOTE])

    async def silent_then_normal(ws):
        if server.connections == 0:
            server.connections += 1
            await ws.wait_closed()
        else:
            await FakeAlpaca.handler(server, ws)

    server.handler = silent_then_normal
    events, _ = await asyncio.wait_for(collect(server, 1, open_timeout=0.2), timeout=5)
    assert isinstance(events[0], Quote)


async def test_rejected_upgrade_is_retried():
    server = FakeAlpaca(["handshake", QUOTE])
    refused = []

    def refuse_first(connection, request):
        if not refused:
            refused.append(True)
            return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "busy\n")
        return None

    async with serve(server.handler, "127.0.0.1", 0, process_request=refuse_first) as srv:
        port = srv.sockets[0].getsockname()[1]
        stream = AlpacaStream(f"ws://127.0.0.1:{port}", "key", "secret", ["AAPL"], backoff=Backoff(rng=lambda: 0.0))
        event = await asyncio.wait_for(anext(stream.events()), timeout=5)
    assert refused and isinstance(event, Quote)


def test_backoff_doubles_up_to_the_cap_and_resets():
    backoff = Backoff(base=1, cap=8, rng=lambda: 1.0)
    assert [backoff.next() for _ in range(5)] == [1, 2, 4, 8, 8]
    backoff.reset()
    assert backoff.next() == 1


def test_backoff_stays_at_the_cap_after_many_failures():
    backoff = Backoff(rng=lambda: 1.0)
    for _ in range(5000):
        backoff.next()
    assert backoff.next() == 60


async def test_unexpected_error_marks_the_stream_stopped(monkeypatch):
    import quantforge.marketdata.stream as stream_module

    def broken(msg, received_at):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(stream_module, "parse_event", broken)
    server = FakeAlpaca(["handshake", QUOTE])
    async with serve(server.handler, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        stream = AlpacaStream(f"ws://127.0.0.1:{port}", "key", "secret", ["AAPL"], backoff=Backoff(rng=lambda: 0.0))
        with pytest.raises(RuntimeError):
            async for _ in stream.events():
                pass
    assert stream.status is StreamStatus.STOPPED
    assert server.connections == 1


def test_requires_symbols():
    with pytest.raises(ValueError):
        AlpacaStream("ws://unused", "k", "s", [])


def test_symbols_are_uppercased_and_deduplicated():
    stream = AlpacaStream("ws://unused", "k", "s", ["aapl", "SPY", "AAPL"])
    assert stream.symbols == ["AAPL", "SPY"]

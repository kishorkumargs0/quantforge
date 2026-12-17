import asyncio
import json
import logging
import random
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from decimal import Decimal

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake

from .events import MarketEvent, parse_event
from .source import StreamStatus

log = logging.getLogger(__name__)

FATAL_CODES = {400, 402, 405, 409, 410}


class StreamError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(f"{code} {msg}")
        self.code = code
        self.fatal = code in FATAL_CODES


class Backoff:

    def __init__(self, base: float = 1.0, cap: float = 60.0, rng: Callable[[], float] = random.random):
        self.base = base
        self.cap = cap
        self.rng = rng
        self.attempt = 0

    def next(self) -> float:
        ceiling = min(self.cap, self.base * 2**self.attempt)
        if ceiling < self.cap:
            self.attempt += 1
        return ceiling * self.rng()

    def reset(self) -> None:
        self.attempt = 0


def _decode(raw: str | bytes) -> list[dict]:
    return json.loads(raw, parse_float=Decimal)


class AlpacaStream:
    def __init__(
        self,
        url: str,
        key: str,
        secret: str,
        symbols: list[str],
        *,
        backoff: Backoff | None = None,
        open_timeout: float = 10.0,
    ):
        if not symbols:
            raise ValueError("at least one symbol is required")
        self.url = url
        self.key = key
        self.secret = secret
        self.symbols = list(dict.fromkeys(sym.upper() for sym in symbols))
        self.backoff = backoff or Backoff()
        self.open_timeout = open_timeout
        self.status = StreamStatus.DISCONNECTED

    async def _expect(self, ws, kind: str, msg: str | None = None) -> dict:
        reply = _decode(await asyncio.wait_for(ws.recv(), self.open_timeout))[0]
        if reply.get("T") == "error":
            raise StreamError(reply["code"], reply["msg"])
        if reply.get("T") != kind or (msg is not None and reply.get("msg") != msg):
            raise StreamError(0, f"unexpected reply: {reply}")
        return reply

    async def _handshake(self, ws) -> None:
        await self._expect(ws, "success", "connected")
        await ws.send(json.dumps({"action": "auth", "key": self.key, "secret": self.secret}))
        await self._expect(ws, "success", "authenticated")
        await ws.send(json.dumps({"action": "subscribe", "trades": self.symbols, "quotes": self.symbols, "bars": self.symbols}))
        await self._expect(ws, "subscription")

    async def events(self) -> AsyncIterator[MarketEvent]:
        while True:
            self.status = StreamStatus.CONNECTING
            try:
                async with connect(self.url, open_timeout=self.open_timeout) as ws:
                    await self._handshake(ws)
                    self.status = StreamStatus.LIVE
                    self.backoff.reset()
                    log.info("stream live on %s for %d symbols", self.url, len(self.symbols))
                    async for raw in ws:
                        received_at = datetime.now(timezone.utc)
                        for msg in _decode(raw):
                            if msg.get("T") == "error":
                                raise StreamError(msg["code"], msg["msg"])
                            event = parse_event(msg, received_at)
                            if event is not None:
                                yield event
            except StreamError as e:
                if e.fatal:
                    self.status = StreamStatus.STOPPED
                    raise
                log.warning("stream error: %s", e)
            except (OSError, TimeoutError, ConnectionClosed, InvalidHandshake) as e:
                log.warning("stream dropped: %r", e)
            except Exception:
                self.status = StreamStatus.STOPPED
                raise

            self.status = StreamStatus.RECONNECTING
            delay = self.backoff.next()
            log.info("reconnecting in %.1fs", delay)
            await asyncio.sleep(delay)

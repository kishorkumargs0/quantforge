import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal

import httpx

from .events import Bar, MarketEvent, parse_event

DATA_URL = "https://data.alpaca.markets"
MAX_BARS = 20_000
_FRACTION = re.compile(r"\.(\d{6})\d+")


@dataclass(frozen=True, slots=True)
class DaySummary:
    symbol: str
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    volume: int | None
    prev_close: Decimal | None


@dataclass(frozen=True, slots=True)
class MarketClock:
    is_open: bool
    timestamp: datetime
    next_open: datetime
    next_close: datetime


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(_FRACTION.sub(r".\1", value.replace("Z", "+00:00")))


def _snapshot_events(symbol: str, snap: dict, received_at: datetime) -> list[MarketEvent]:
    kinds = {"latestTrade": "t", "latestQuote": "q", "minuteBar": "b"}
    events = []
    for key, kind in kinds.items():
        if snap.get(key):
            event = parse_event({**snap[key], "T": kind, "S": symbol}, received_at)
            if event is not None:
                events.append(replace(event, received_at=min(received_at, event.timestamp)))
    return events


def _price(value) -> Decimal | None:
    return None if value is None else Decimal(value)


def _day_summary(symbol: str, snap: dict) -> DaySummary:
    day = snap.get("dailyBar") or {}
    prev = snap.get("prevDailyBar") or {}
    volume = day.get("v")
    return DaySummary(
        symbol=symbol,
        open=_price(day.get("o")),
        high=_price(day.get("h")),
        low=_price(day.get("l")),
        close=_price(day.get("c")),
        volume=int(volume) if volume is not None else None,
        prev_close=_price(prev.get("c")),
    )


class AlpacaRest:
    def __init__(self, client: httpx.AsyncClient, key: str, secret: str, *, trading_url: str, feed: str, data_url: str = DATA_URL):
        self.client = client
        self.trading_url = trading_url.rstrip("/")
        self.data_url = data_url.rstrip("/")
        self.feed = feed
        self._headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}

    async def _get(self, url: str, params: dict | None = None):
        res = await self.client.get(url, params=params, headers=self._headers)
        res.raise_for_status()
        return json.loads(res.content, parse_float=Decimal)

    async def snapshots(self, symbols: list[str]) -> tuple[dict[str, DaySummary], list[MarketEvent]]:
        if not symbols:
            return {}, []
        body = await self._get(f"{self.data_url}/v2/stocks/snapshots", {"symbols": ",".join(symbols), "feed": self.feed})
        received_at = datetime.now(timezone.utc)
        days = {}
        events = []
        for symbol, snap in body.items():
            if not snap:
                continue
            days[symbol] = _day_summary(symbol, snap)
            events.extend(_snapshot_events(symbol, snap, received_at))
        return days, events

    async def bars(self, symbol: str, timeframe: str, start: datetime, end: datetime | None = None) -> list[Bar]:
        params = {
            "timeframe": timeframe,
            "start": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "feed": self.feed,
            "adjustment": "split",
            "limit": 10_000,
        }
        if end is not None:
            params["end"] = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        bars: list[Bar] = []
        while True:
            body = await self._get(f"{self.data_url}/v2/stocks/{symbol}/bars", params)
            for raw in body.get("bars") or []:
                bar = parse_event({**raw, "T": "b", "S": symbol}, datetime.now(timezone.utc))
                bars.append(replace(bar, received_at=bar.timestamp))
            token = body.get("next_page_token")
            if not token or len(bars) >= MAX_BARS:
                return bars
            params["page_token"] = token

    async def trading_get(self, path: str, params: dict | None = None):
        return await self._get(f"{self.trading_url}{path}", params)

    async def trading_send(self, method: str, path: str, body: dict):
        res = await self.client.request(method, f"{self.trading_url}{path}", json=body, headers=self._headers)
        res.raise_for_status()
        return json.loads(res.content, parse_float=Decimal)

    async def clock(self) -> MarketClock:
        body = await self._get(f"{self.trading_url}/v2/clock")
        return MarketClock(
            is_open=bool(body["is_open"]),
            timestamp=parse_iso(body["timestamp"]),
            next_open=parse_iso(body["next_open"]),
            next_close=parse_iso(body["next_close"]),
        )

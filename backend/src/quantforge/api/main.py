import argparse
import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import uvicorn
from fastapi import FastAPI

from quantforge.config import Settings
from quantforge.marketdata import AlpacaRest, AlpacaStream, CandleBuilder, MarketHub, MarketState
from quantforge.portfolio import AlpacaPortfolio
from quantforge.risk import RiskEngine, RiskLimits

from .app import create_app
from .history import BarHistory
from .risk import refresh_account
from .service import MarketService

log = logging.getLogger(__name__)


async def refresh_market_data(service: MarketService, rest: AlpacaRest, interval: float) -> None:
    while True:
        if rest.feed != "test":
            try:
                days, events = await rest.snapshots(service.symbols)
                service.days.update(days)
                for event in events:
                    service.hub.publish(event)
            except httpx.HTTPError as e:
                log.warning("snapshot refresh failed: %s", e)
        try:
            service.clock = await rest.clock()
        except httpx.HTTPError as e:
            log.warning("market clock refresh failed: %s", e)
        await asyncio.sleep(interval)


async def _supervise(task, name: str) -> None:
    try:
        await task
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("%s stopped", name)


def build_app(settings: Settings, symbols: list[str], feed: str) -> FastAPI:
    key = settings.apca_api_key_id
    secret = settings.apca_api_secret_key.get_secret_value()
    stream = AlpacaStream(settings.stream_url(feed), key, secret, symbols)
    hub = MarketHub(stream, MarketState(stale_after=timedelta(seconds=settings.stale_after_seconds)))
    candles = CandleBuilder()
    hub.add_listener(candles.apply)
    service = MarketService(hub, feed=feed, symbols=stream.symbols, candles=candles)
    service.risk = RiskEngine(RiskLimits.from_settings(settings), state_file=settings.state_dir / "risk.json")
    service.mode = settings.trading_mode

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(timeout=10) as client:
            rest = AlpacaRest(client, key, secret, trading_url=settings.apca_api_base_url, feed=feed)
            service.history = BarHistory(rest)
            tasks = [
                asyncio.create_task(_supervise(hub.run(), "market stream")),
                asyncio.create_task(_supervise(refresh_market_data(service, rest, settings.snapshot_refresh_seconds), "market data refresh")),
                asyncio.create_task(_supervise(refresh_account(service, AlpacaPortfolio(rest), settings.account_refresh_seconds), "account refresh")),
            ]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    return create_app(service, cors_origins=settings.cors_origins, lifespan=lifespan)


def run() -> None:
    parser = argparse.ArgumentParser(prog="quantforge-api")
    parser.add_argument("symbols", nargs="*")
    parser.add_argument("--feed", help="iex (default), sip, or test")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    app = build_app(settings, args.symbols or settings.watchlist, args.feed or settings.apca_data_feed)
    uvicorn.run(app, host=args.host or settings.api_host, port=args.port or settings.api_port)

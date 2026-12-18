import asyncio
from collections.abc import Sequence
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .history import ChartRequestError
from .service import MarketService


async def _wait_for_close(ws: WebSocket) -> None:
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            return


def create_app(service: MarketService, *, cors_origins: Sequence[str] = (), push_interval: float = 0.1, lifespan=None) -> FastAPI:
    app = FastAPI(title="QuantForge", lifespan=lifespan)
    if cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins), allow_methods=["GET"], allow_headers=["*"])

    @app.get("/api/status")
    def status() -> dict:
        return service.status()

    @app.get("/api/watchlist")
    def watchlist() -> dict:
        return {"status": service.status(), "symbols": service.views(datetime.now(timezone.utc))}

    @app.get("/api/bars/{symbol}")
    async def bars(symbol: str, range: str = "1D") -> dict:
        if service.history is None:
            raise HTTPException(503, "Price history is not available yet. Try again in a few seconds.")
        if service.feed == "test":
            raise HTTPException(404, "The test feed has no price history.")
        symbol = symbol.upper()
        try:
            return await service.history.get(symbol, range)
        except ChartRequestError as e:
            raise HTTPException(422, str(e)) from e
        except httpx.HTTPStatusError as e:
            raise HTTPException(502, f"Alpaca returned {e.response.status_code} for {symbol} price history.") from e
        except httpx.HTTPError as e:
            raise HTTPException(502, "Could not reach Alpaca for price history.") from e
        except (ValueError, KeyError, TypeError, ArithmeticError) as e:
            raise HTTPException(502, f"Alpaca sent {symbol} price history that could not be read.") from e

    @app.websocket("/ws/market")
    async def market(ws: WebSocket) -> None:
        await ws.accept()
        closed = asyncio.create_task(_wait_for_close(ws))
        try:
            with service.hub.subscribe() as sub:
                views = service.views(datetime.now(timezone.utc))
                stale = {view["symbol"]: view["stale"] for view in views}
                current_status = service.status()
                await ws.send_json({"type": "snapshot", "status": current_status, "symbols": views})

                while True:
                    await asyncio.wait([closed], timeout=push_interval)
                    if closed.done():
                        break

                    dirty = {event.symbol for event in sub.drain()}
                    if sub.lagged:
                        sub.lagged = False
                        dirty = set(service.symbols)

                    now = datetime.now(timezone.utc)
                    for symbol in service.symbols:
                        if service.hub.state.is_stale(symbol, now) != stale.get(symbol):
                            dirty.add(symbol)

                    updates = [service.symbol_view(symbol, now) for symbol in service.symbols if symbol in dirty]
                    if updates:
                        stale.update({view["symbol"]: view["stale"] for view in updates})
                        await ws.send_json({"type": "update", "symbols": updates})

                    new_status = service.status()
                    if new_status != current_status:
                        current_status = new_status
                        await ws.send_json({"type": "status", "status": current_status})
        except WebSocketDisconnect:
            pass
        finally:
            closed.cancel()

    return app

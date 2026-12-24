import asyncio
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from quantforge.backtest import BacktestSettings, run_backtest
from quantforge.strategy import StrategyError, build_strategy, defaults, describe, long_only, run_strategy

from .backtests import backtest_json
from .history import ChartRequestError
from .risk import risk_json
from .robot import robot_json
from .signals import bar_from_json, signal_json
from .service import MarketService


class EmergencyStop(BaseModel):
    active: bool


class RobotSwitch(BaseModel):
    enabled: bool
    strategy: str | None = None


async def _wait_for_close(ws: WebSocket) -> None:
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            return


def create_app(service: MarketService, *, cors_origins: Sequence[str] = (), push_interval: float = 0.1, lifespan=None) -> FastAPI:
    app = FastAPI(title="QuantForge", lifespan=lifespan)
    if cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins), allow_methods=["GET", "POST"], allow_headers=["*"])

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

    @app.get("/api/strategies")
    def strategies() -> dict:
        return {"strategies": describe()}

    @app.get("/api/signals/{symbol}")
    async def signals(symbol: str, request: Request, range: str = "1D", strategy: str = "sma_cross") -> dict:
        overrides = {key: value for key, value in request.query_params.items() if key not in ("range", "strategy")}
        try:
            chosen = build_strategy(strategy, **overrides)
        except StrategyError as e:
            raise HTTPException(422, str(e)) from e
        history = await bars(symbol, range)
        series = [bar_from_json(history["symbol"], raw) for raw in history["bars"]]
        try:
            taken = long_only(run_strategy(chosen, series))
        except ArithmeticError as e:
            raise HTTPException(502, f"{history['symbol']} price history could not be run through {strategy}.") from e
        return {
            "symbol": history["symbol"],
            "range": history["range"],
            "timeframe": history["timeframe"],
            "strategy": strategy,
            "params": {key: str(getattr(chosen, key)) for key in defaults(strategy)},
            "warmup": chosen.warmup,
            "signals": [signal_json(signal) for signal in taken],
        }

    @app.get("/api/backtest/{symbol}")
    async def backtest(
        symbol: str, request: Request, range: str = "1Y", strategy: str = "sma_cross", cash: str = "10000", slippage_bps: str = "5"
    ) -> dict:
        reserved = ("range", "strategy", "cash", "slippage_bps")
        overrides = {key: value for key, value in request.query_params.items() if key not in reserved}
        try:
            chosen = build_strategy(strategy, **overrides)
        except StrategyError as e:
            raise HTTPException(422, str(e)) from e
        try:
            amounts = Decimal(cash), Decimal(slippage_bps)
        except InvalidOperation as e:
            raise HTTPException(422, "cash and slippage_bps must be numbers") from e
        try:
            settings = BacktestSettings(cash=amounts[0], slippage_bps=amounts[1])
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        history = await bars(symbol, range)
        series = [bar_from_json(history["symbol"], raw) for raw in history["bars"]]
        try:
            body = backtest_json(run_backtest(chosen, series, settings))
        except (ArithmeticError, ValueError) as e:
            raise HTTPException(502, f"{history['symbol']} price history could not be run through {strategy}.") from e
        return {
            "symbol": history["symbol"],
            "range": history["range"],
            "timeframe": history["timeframe"],
            "strategy": strategy,
            "params": {key: str(getattr(chosen, key)) for key in defaults(strategy)},
            **body,
        }

    @app.get("/api/risk")
    def risk() -> dict:
        return risk_json(service)

    @app.post("/api/risk/emergency-stop")
    def emergency_stop(change: EmergencyStop) -> dict:
        service.risk.set_emergency_stop(change.active, datetime.now(timezone.utc))
        return risk_json(service)

    @app.get("/api/robot")
    def robot() -> dict:
        return robot_json(service)

    @app.post("/api/robot")
    async def switch_robot(change: RobotSwitch) -> dict:
        if service.robot is None:
            raise HTTPException(409, service.robot_unavailable or "The robot isn't available on this server.")
        if change.enabled:
            try:
                service.robot.request_start(change.strategy)
            except StrategyError as e:
                raise HTTPException(422, str(e)) from e
        else:
            service.robot.stop("Robot turned off from the app.")
        return robot_json(service)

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

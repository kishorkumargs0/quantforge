from quantforge.marketdata import AlpacaRest

from .model import TrackedOrder

SAFE_CONFIG = {"no_shorting": True, "max_margin_multiplier": "1"}


class AlpacaBroker:
    def __init__(self, rest: AlpacaRest):
        self.rest = rest

    async def submit(self, order: TrackedOrder) -> dict:
        return await self.rest.trading_send(
            "POST",
            "/v2/orders",
            {
                "symbol": order.symbol,
                "qty": str(order.qty),
                "side": order.side.value,
                "type": "market",
                "time_in_force": "day",
                "client_order_id": order.client_id,
            },
        )

    async def fetch(self, client_id: str) -> dict:
        return await self.rest.trading_get("/v2/orders:by_client_order_id", {"client_order_id": client_id})

    async def open_orders(self) -> list[dict]:
        return await self.rest.trading_get("/v2/orders", {"status": "open", "limit": 500}) or []

    async def account_config(self) -> dict:
        return await self.rest.trading_get("/v2/account/configurations")

    async def make_config_safe(self) -> dict:
        return await self.rest.trading_send("PATCH", "/v2/account/configurations", SAFE_CONFIG)

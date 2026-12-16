import argparse
import asyncio
import logging

from quantforge.config import Settings

from . import AlpacaStream, Bar, Quote, Trade

WATCHLIST = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD"]


def describe(event) -> str:
    ts = event.timestamp.strftime("%H:%M:%S.%f")[:-3]
    if isinstance(event, Quote):
        return f"{ts}  {event.symbol:<6} quote  bid {event.bid} x {event.bid_size}  ask {event.ask} x {event.ask_size}  spread {event.spread}"
    if isinstance(event, Trade):
        return f"{ts}  {event.symbol:<6} trade  {event.price} x {event.size}"
    if isinstance(event, Bar):
        return f"{ts}  {event.symbol:<6} bar    O {event.open}  H {event.high}  L {event.low}  C {event.close}  V {event.volume}"
    return repr(event)


async def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m quantforge.marketdata")
    parser.add_argument("symbols", nargs="*", default=WATCHLIST)
    parser.add_argument("--feed", help="iex (default), sip, or test")
    args = parser.parse_args()

    settings = Settings()
    stream = AlpacaStream(
        settings.stream_url(args.feed),
        settings.apca_api_key_id,
        settings.apca_api_secret_key.get_secret_value(),
        args.symbols,
    )
    async for event in stream.events():
        print(describe(event), flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

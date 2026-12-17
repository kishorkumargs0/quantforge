import { serverBase } from "./api";
import { StatusBar } from "./components/StatusBar";
import { Watchlist } from "./components/Watchlist";
import { useMarketStream } from "./useMarketStream";

export function App() {
  const market = useMarketStream();
  const loaded = market.order.length > 0;

  return (
    <div className="app">
      <StatusBar connection={market.connection} status={market.status} />
      <main>
        {loaded && (
          <Watchlist order={market.order} symbols={market.symbols} ticks={market.ticks} offline={market.connection !== "open"} />
        )}
        {!loaded && market.connection === "closed" && (
          <p className="notice">
            Can't reach the QuantForge server at {serverBase()}. Start it with <code>uv run quantforge-api</code> in the
            backend folder. This page reconnects on its own.
          </p>
        )}
        {!loaded && market.connection !== "closed" && <p className="notice">Connecting to the QuantForge server.</p>}
      </main>
    </div>
  );
}

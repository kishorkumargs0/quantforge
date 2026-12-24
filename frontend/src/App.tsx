import { useState } from "react";

import { serverBase } from "./api";
import { BacktestPanel } from "./components/BacktestPanel";
import { PriceChart, type ChartSelection } from "./components/PriceChart";
import { RiskPanel } from "./components/RiskPanel";
import { RobotPanel } from "./components/RobotPanel";
import { StatusBar } from "./components/StatusBar";
import { Watchlist } from "./components/Watchlist";
import { useMarketStream } from "./useMarketStream";
import { useRisk } from "./useRisk";
import { useRobot } from "./useRobot";
import { useStrategies } from "./useStrategy";

export function App() {
  const market = useMarketStream();
  const [chosen, setChosen] = useState<string | null>(null);
  const strategies = useStrategies(market.connection === "open");
  const [view, setView] = useState<ChartSelection | null>(null);
  const risk = useRisk(market.connection === "open");
  const robot = useRobot(market.connection === "open");
  const loaded = market.order.length > 0;
  const selected = chosen && market.order.includes(chosen) ? chosen : (market.order[0] ?? null);

  return (
    <div className="app">
      <StatusBar connection={market.connection} status={market.status} mode={risk.status?.mode ?? null} />
      <main>
        {loaded && (
          <RiskPanel
            status={risk.status}
            error={risk.error}
            symbol={selected}
            onEmergencyStop={risk.setStop}
            pending={risk.pending}
            online={market.connection === "open"}
          />
        )}
        {loaded && (
          <RobotPanel
            status={robot.status}
            error={robot.error}
            pending={robot.pending}
            strategies={strategies}
            onSwitch={robot.setEnabled}
            online={market.connection === "open"}
          />
        )}
        {loaded && selected && (
          <PriceChart symbol={selected} candle={market.symbols[selected]?.candle} strategies={strategies} onSelectionChange={setView} />
        )}
        {loaded && view?.strategy && view.symbol === selected && <BacktestPanel symbol={view.symbol} range={view.range} strategy={view.strategy} />}
        {loaded && (
          <Watchlist
            order={market.order}
            symbols={market.symbols}
            ticks={market.ticks}
            offline={market.connection !== "open"}
            selected={selected}
            onSelect={setChosen}
          />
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

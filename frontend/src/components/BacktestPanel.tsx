import type { BacktestTrade, ChartRange, StrategyInfo } from "../api";
import { formatMoney, formatRatio, trend } from "../format";
import { useBacktest } from "../useBacktest";
import { EquityChart } from "./EquityChart";

const MARKET_TZ = "America/New_York";
const MAX_TRADES = 20;
const dateOnly = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric", year: "numeric" });
const dateTime = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

interface BacktestPanelProps {
  symbol: string;
  range: ChartRange;
  strategy: StrategyInfo;
}

export function BacktestPanel({ symbol, range, strategy }: BacktestPanelProps) {
  const { result, error } = useBacktest(symbol, range, strategy.name);
  const when = (iso: string) => (result?.timeframe === "1Day" ? dateOnly : dateTime).format(new Date(iso));

  return (
    <section className="backtest-panel" aria-label="Backtest">
      <div className="backtest-head">
        <h2>Backtest</h2>
        <p>
          {strategy.title} on {symbol} over {range}
          {result && (
            <>
              , starting with {formatMoney(result.settings.cash)}. It buys whole shares at the next bar's open and pays{" "}
              {Number(result.settings.slippage_bps) / 100}% slippage on every fill. An open trade is valued at the last close.
            </>
          )}
        </p>
      </div>

      {error && <p className="backtest-message error">{error}</p>}
      {!error && !result && <p className="backtest-message">Running the backtest.</p>}
      {result && (
        <>
          <dl className="backtest-stats">
            <Stat label="Return" value={formatRatio(result.stats.total_return)} tone={ratioTone(result.stats.total_return)} />
            <Stat label="Buy and hold" value={formatRatio(result.stats.buy_hold_return)} tone={ratioTone(result.stats.buy_hold_return)} />
            <Stat label="Max drawdown" value={formatRatio(result.stats.max_drawdown, false)} />
            <Stat label="Final value" value={formatMoney(result.stats.final_equity)} />
            <Stat label="Closed trades" value={String(result.stats.trades)} />
            <Stat label="Win rate" value={formatRatio(result.stats.win_rate, false)} />
            <Stat label="Average trade" value={formatRatio(result.stats.avg_trade_return)} tone={ratioTone(result.stats.avg_trade_return)} />
            <Stat label="Time in market" value={formatRatio(result.stats.exposure, false)} />
            <Stat label="Slippage paid" value={formatMoney(result.stats.costs)} />
          </dl>

          {result.equity.length > 1 && (
            <figure className="backtest-equity">
              <EquityChart points={result.equity} timeframe={result.timeframe} />
              <figcaption>
                <span className="legend-key strategy">{strategy.title}</span>
                <span className="legend-key hold">Buy and hold</span>
              </figcaption>
            </figure>
          )}

          {result.trades.length === 0 ? (
            <p className="backtest-message">
              No trades in this range. Try a longer range or another strategy.
            </p>
          ) : (
            <TradeTable trades={result.trades} when={when} />
          )}
        </>
      )}
    </section>
  );
}

function ratioTone(value: string | null): "up" | "down" | "flat" {
  return value == null ? "flat" : trend((Number(value) * 100).toFixed(2));
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" | "flat" }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={tone}>{value}</dd>
    </div>
  );
}

function TradeTable({ trades, when }: { trades: BacktestTrade[]; when: (iso: string) => string }) {
  const latest = trades.slice(-MAX_TRADES).reverse();
  return (
    <div className="table-wrap">
      <table className="trades">
        <caption>{trades.length > MAX_TRADES ? `Latest ${MAX_TRADES} of ${trades.length} trades` : "Trades"}</caption>
        <thead>
          <tr>
            <th scope="col">Bought</th>
            <th scope="col">Sold</th>
            <th scope="col">Shares</th>
            <th scope="col">P&amp;L</th>
            <th scope="col">Return</th>
          </tr>
        </thead>
        <tbody>
          {latest.map((t) => (
            <tr key={t.entry_t}>
              <td title={t.entry_reason}>
                {when(t.entry_t)} at {formatMoney(t.entry_price)}
              </td>
              <td title={t.exit_reason ?? undefined}>{t.open ? "Still open" : `${when(t.exit_t!)} at ${formatMoney(t.exit_price)}`}</td>
              <td>{t.shares}</td>
              <td className={trend(t.pnl)}>{formatMoney(t.pnl)}</td>
              <td className={ratioTone(t.return_pct)}>{formatRatio(t.return_pct)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

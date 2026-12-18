import type { SymbolView } from "../api";
import { formatChange, formatClock, formatPercent, formatPrice, formatVolume, trend } from "../format";
import type { Tick } from "../marketReducer";
import { RangeBar } from "./RangeBar";

interface RowProps {
  view: SymbolView;
  tick?: Tick;
  selected: boolean;
  onSelect?: (symbol: string) => void;
}

function Row({ view, tick, selected, onSelect }: RowProps) {
  const move = trend(view.change);
  const className = [view.stale && "stale", selected && "selected"].filter(Boolean).join(" ") || undefined;
  return (
    <tr className={className}>
      <th scope="row">
        {onSelect ? (
          <button type="button" className="symbol-button" aria-pressed={selected} onClick={() => onSelect(view.symbol)}>
            {view.symbol}
          </button>
        ) : (
          view.symbol
        )}
      </th>
      <td key={tick?.seq} className={`num last${tick ? ` tick-${tick.direction}` : ""}`}>
        {formatPrice(view.last)}
      </td>
      <td className={`num narrow-hide ${move}`}>{formatChange(view.change)}</td>
      <td className={`num ${move}`}>{formatPercent(view.change_pct)}</td>
      <td className="num optional">{formatPrice(view.bid)}</td>
      <td className="num optional">{formatPrice(view.ask)}</td>
      <td className="num optional">{formatPrice(view.spread)}</td>
      <td className="num optional">{formatVolume(view.volume)}</td>
      <td className="optional">
        <span className="range-cell">
          <span className="range-low">{formatPrice(view.low)}</span>
          <RangeBar low={view.low} high={view.high} last={view.last} />
          <span className="range-high">{formatPrice(view.high)}</span>
        </span>
      </td>
      <td className="num updated">
        {formatClock(view.updated_at)}
        {view.stale && <span className="stale-tag">stale</span>}
      </td>
    </tr>
  );
}

interface WatchlistProps {
  order: string[];
  symbols: Record<string, SymbolView>;
  ticks: Record<string, Tick>;
  offline?: boolean;
  selected?: string | null;
  onSelect?: (symbol: string) => void;
}

export function Watchlist({ order, symbols, ticks, offline = false, selected = null, onSelect }: WatchlistProps) {
  return (
    <div className={offline ? "table-wrap offline" : "table-wrap"} aria-busy={offline}>
      <table className="watchlist">
        <thead>
          <tr>
            <th scope="col">Symbol</th>
            <th scope="col" className="num">Last</th>
            <th scope="col" className="num narrow-hide">Change</th>
            <th scope="col" className="num">%</th>
            <th scope="col" className="num optional">Bid</th>
            <th scope="col" className="num optional">Ask</th>
            <th scope="col" className="num optional">Spread</th>
            <th scope="col" className="num optional">Volume</th>
            <th scope="col" className="optional">Day range</th>
            <th scope="col" className="num">Updated (ET)</th>
          </tr>
        </thead>
        <tbody>
          {order.map((symbol) => (
            <Row key={symbol} view={symbols[symbol]} tick={ticks[symbol]} selected={symbol === selected} onSelect={onSelect} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

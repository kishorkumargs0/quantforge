import { useEffect, useRef, useState } from "react";

import type { RobotOrder, RobotStatus, StrategyInfo } from "../api";
import { formatMoney } from "../format";
import type { RobotSwitch } from "../useRobot";

const MARKET_TZ = "America/New_York";
const CONFIRM_MS = 5_000;
const MIN_CONFIRM_MS = 400;
const SHOWN = 10;
const time = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, hour: "numeric", minute: "2-digit", second: "2-digit" });
const day = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric" });
const STATE_LABEL: Record<RobotOrder["state"], string> = {
  sending: "Sending",
  unknown: "Checking",
  open: "Open",
  partially_filled: "Partly filled",
  filled: "Filled",
  canceled: "Canceled",
  rejected: "Rejected",
  failed: "Failed",
};

function when(iso: string): string {
  const at = new Date(iso);
  const date = day.format(at);
  return date === day.format(new Date()) ? `${time.format(at)} ET` : `${date}, ${time.format(at)} ET`;
}

interface RobotPanelProps {
  status: RobotStatus | null;
  error: string | null;
  pending?: RobotSwitch | null;
  strategies: StrategyInfo[];
  onSwitch: (enabled: boolean, strategy?: string) => void;
  online?: boolean;
}

export function RobotPanel({ status, error, pending = null, strategies, onSwitch, online = true }: RobotPanelProps) {
  const [choice, setChoice] = useState<string | null>(null);

  if (!status) {
    return (
      <section className="robot-panel" aria-label="Trading robot">
        <p className="robot-message">{error ?? "Loading the robot."}</p>
      </section>
    );
  }

  const running = status.enabled || status.warming;
  const wanted = choice ?? status.strategy?.name;
  const chosen = strategies.find((s) => s.name === wanted) ?? strategies[0] ?? null;
  const mode = !status.available ? "unavailable" : status.warming ? "warming" : status.enabled ? "on" : "off";
  const label = { unavailable: "Unavailable", warming: "Warming up", on: status.strategy ? `On: ${status.strategy.title}` : "On", off: "Off" }[mode];

  return (
    <section className={mode === "on" && online ? "robot-panel on" : "robot-panel"} aria-label="Trading robot">
      <div className="robot-head">
        <h2>Robot</h2>
        <span className={`robot-state ${online ? mode : "off"}`} role="status">
          {online ? label : `Last seen: ${label}`}
        </span>
        <div className="robot-controls">
          {status.available && !running && chosen && (
            <label className="robot-strategy">
              <span>Strategy</span>
              <select value={chosen.name} onChange={(e) => setChoice(e.target.value)} disabled={pending !== null}>
                {strategies.map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {status.available && (running || pending === "start") && (
            <button type="button" className="robot-switch stop" disabled={pending === "stop"} onClick={() => onSwitch(false)}>
              {pending === "stop" ? "Stopping" : "Stop robot"}
            </button>
          )}
          {status.available && !running && pending !== "start" && chosen && (
            <StartButton key={chosen.name} title={chosen.title} disabled={pending !== null || !online} onConfirm={() => onSwitch(true, chosen.name)} />
          )}
        </div>
      </div>

      {!online && status.available && (
        <p className="robot-message error">Can't reach the server. This is the last known state, and the robot may still be trading.</p>
      )}
      {status.available && !running && !chosen && <p className="robot-message">The list of strategies hasn't loaded, so the robot can't start yet.</p>}
      {!status.available && status.unavailable_reason && <p className="robot-message">{status.unavailable_reason}</p>}
      {error && <p className="robot-message error">{error}</p>}
      {status.blocks.length > 0 && (
        <ul className="robot-blocks">
          {status.blocks.map((b) => (
            <li key={b.reason}>{b.message}</li>
          ))}
        </ul>
      )}
      {status.available && (
        <p className="robot-message">
          {running
            ? `Watching ${status.symbols.join(", ")} on 1-minute bars. Every order goes through the risk checks first.`
            : "When it's on, the robot trades the watchlist on 1-minute bars with the chosen strategy. It only sends market orders while the market is open."}
          {status.market_open === false && running ? " The market is closed, so signals are logged but not traded." : ""}
        </p>
      )}

      {status.activity.length > 0 && (
        <ol className="robot-activity" aria-label="Robot activity">
          {status.activity.slice(0, SHOWN).map((a, i) => (
            <li key={`${a.at}-${i}`} className={a.kind}>
              <time dateTime={a.at}>{when(a.at)}</time>
              {a.symbol && <strong>{a.symbol}</strong>}
              <span>{a.message}</span>
            </li>
          ))}
        </ol>
      )}

      {status.orders.length > 0 && (
        <div className="table-wrap">
          <table className="robot-orders">
            <caption>Orders</caption>
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Order</th>
                <th scope="col">Status</th>
                <th scope="col">Fill</th>
                <th scope="col">Why</th>
              </tr>
            </thead>
            <tbody>
              {status.orders.slice(0, SHOWN).map((o) => (
                <tr key={o.id}>
                  <td>{when(o.created_at)}</td>
                  <td className={o.side === "buy" ? "up" : "down"}>
                    {o.side === "buy" ? "Buy" : "Sell"} {o.qty} {o.symbol}
                  </td>
                  <td>
                    {STATE_LABEL[o.state]}
                    {o.error && <span className="order-error">{o.error}</span>}
                  </td>
                  <td>{o.filled_avg_price ? `${o.filled_qty} at ${formatMoney(o.filled_avg_price)}` : "·"}</td>
                  <td className="why">{o.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function StartButton({ title, disabled, onConfirm }: { title: string; disabled: boolean; onConfirm: () => void }) {
  const [armed, setArmed] = useState(false);
  const armedAt = useRef(0);

  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmed(false), CONFIRM_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  return (
    <button
      type="button"
      className="robot-switch"
      disabled={disabled}
      onClick={(e) => {
        if (!armed) {
          armedAt.current = performance.now();
          return setArmed(true);
        }
        if (e.detail > 1 || performance.now() - armedAt.current < MIN_CONFIRM_MS) return;
        setArmed(false);
        onConfirm();
      }}
    >
      {armed ? `Confirm: start ${title}` : "Start robot"}
    </button>
  );
}

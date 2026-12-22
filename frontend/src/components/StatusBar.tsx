import type { MarketStatus } from "../api";
import { formatSession } from "../format";
import type { Connection } from "../marketReducer";

type Tone = "good" | "warn" | "bad";

function streamLabel(connection: Connection, status: MarketStatus | null): [string, Tone] {
  if (connection !== "open") return ["Server offline", "bad"];
  switch (status?.stream) {
    case "live":
      return ["Live", "good"];
    case "stopped":
      return ["Stream stopped", "bad"];
    default:
      return ["Connecting to Alpaca", "warn"];
  }
}

function feedNote(feed: string | undefined): string | null {
  if (feed === "iex") return "IEX feed: prices from one exchange, not the whole market";
  if (feed === "test") return "Test feed: simulated data";
  return null;
}

interface StatusBarProps {
  connection: Connection;
  status: MarketStatus | null;
  mode?: "paper" | "live" | null;
}

export function StatusBar({ connection, status, mode = null }: StatusBarProps) {
  const [label, tone] = streamLabel(connection, status);
  const note = feedNote(status?.feed);
  return (
    <header className="status-bar">
      <div className="brand">
        <h1>QuantForge</h1>
        {mode && <span className={`mode ${mode}`}>{mode === "live" ? "Live money" : "Paper trading"}</span>}
      </div>
      <div className="status-items">
        <span className={`connection ${tone}`} role="status">
          <span className="dot" aria-hidden="true" />
          {label}
        </span>
        <span>{formatSession(status)}</span>
        {note && <span className="muted">{note}</span>}
      </div>
    </header>
  );
}

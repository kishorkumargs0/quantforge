export type StreamState = "disconnected" | "connecting" | "live" | "reconnecting" | "stopped";

export interface MarketStatus {
  stream: StreamState;
  feed: string;
  market_open: boolean | null;
  next_open: string | null;
  next_close: string | null;
}

export interface SymbolView {
  symbol: string;
  last: string | null;
  last_size: number | null;
  bid: string | null;
  bid_size: number | null;
  ask: string | null;
  ask_size: number | null;
  spread: string | null;
  prev_close: string | null;
  change: string | null;
  change_pct: string | null;
  open: string | null;
  high: string | null;
  low: string | null;
  volume: number | null;
  updated_at: string | null;
  received_at: string | null;
  stale: boolean;
}

export type ServerMessage =
  | { type: "snapshot"; status: MarketStatus; symbols: SymbolView[] }
  | { type: "update"; symbols: SymbolView[] }
  | { type: "status"; status: MarketStatus };

export function serverBase(): string {
  return import.meta.env.VITE_API_URL ?? window.location.origin;
}

export function marketSocketUrl(base: string = serverBase()): string {
  const url = new URL("ws/market", base.endsWith("/") ? base : `${base}/`);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

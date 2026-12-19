export type StreamState = "disconnected" | "connecting" | "live" | "reconnecting" | "stopped";

export interface MarketStatus {
  stream: StreamState;
  feed: string;
  market_open: boolean | null;
  next_open: string | null;
  next_close: string | null;
}

export interface Candle {
  t: string;
  o: string;
  h: string;
  l: string;
  c: string;
  v: number;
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
  candle?: Candle | null;
}

export const CHART_RANGES = ["1D", "5D", "1M", "6M", "1Y"] as const;
export type ChartRange = (typeof CHART_RANGES)[number];

export interface BarsResponse {
  symbol: string;
  range: ChartRange;
  timeframe: string;
  bars: Candle[];
}

export interface StrategyInfo {
  name: string;
  title: string;
  description: string;
  params: Record<string, string>;
}

export interface TradeSignal {
  t: string;
  side: "buy" | "sell";
  price: string;
  reason: string;
}

export interface SignalsResponse {
  symbol: string;
  range: ChartRange;
  timeframe: string;
  strategy: string;
  params: Record<string, string>;
  warmup: number;
  signals: TradeSignal[];
}

export interface BacktestTrade {
  entry_t: string;
  entry_price: string;
  shares: number;
  exit_t: string | null;
  exit_price: string | null;
  pnl: string;
  return_pct: string;
  entry_reason: string;
  exit_reason: string | null;
  open: boolean;
}

export interface BacktestResponse {
  symbol: string;
  range: ChartRange;
  timeframe: string;
  strategy: string;
  params: Record<string, string>;
  settings: { cash: string; slippage_bps: string };
  stats: {
    start_equity: string;
    final_equity: string;
    total_return: string;
    buy_hold_return: string | null;
    max_drawdown: string;
    trades: number;
    wins: number;
    win_rate: string | null;
    avg_trade_return: string | null;
    exposure: string;
    costs: string;
  };
  equity: { t: string; v: string; hold: string }[];
  trades: BacktestTrade[];
}

export type ServerMessage =
  | { type: "snapshot"; status: MarketStatus; symbols: SymbolView[] }
  | { type: "update"; symbols: SymbolView[] }
  | { type: "status"; status: MarketStatus };

export function serverBase(): string {
  return import.meta.env.VITE_API_URL ?? window.location.origin;
}

function withSlash(base: string): string {
  return base.endsWith("/") ? base : `${base}/`;
}

export function marketSocketUrl(base: string = serverBase()): string {
  const url = new URL("ws/market", withSlash(base));
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

export async function fetchBars(symbol: string, range: ChartRange, signal?: AbortSignal, base: string = serverBase()): Promise<BarsResponse> {
  const url = new URL(`api/bars/${encodeURIComponent(symbol)}`, withSlash(base));
  url.searchParams.set("range", range);
  const res = await fetch(url, { signal });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `The server answered ${res.status} for ${symbol} price history.`;
    throw new Error(detail);
  }
  return res.json();
}

async function getJson<T>(url: URL, what: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `The server answered ${res.status} for ${what}.`;
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchStrategies(signal?: AbortSignal, base: string = serverBase()): Promise<StrategyInfo[]> {
  const body = await getJson<{ strategies?: StrategyInfo[] }>(new URL("api/strategies", withSlash(base)), "the strategy list", signal);
  return Array.isArray(body.strategies) ? body.strategies : [];
}

export async function fetchSignals(symbol: string, range: ChartRange, strategy: string, signal?: AbortSignal, base: string = serverBase()): Promise<SignalsResponse> {
  const url = new URL(`api/signals/${encodeURIComponent(symbol)}`, withSlash(base));
  url.searchParams.set("range", range);
  url.searchParams.set("strategy", strategy);
  return getJson<SignalsResponse>(url, `${symbol} signals`, signal);
}

export async function fetchBacktest(symbol: string, range: ChartRange, strategy: string, signal?: AbortSignal, base: string = serverBase()): Promise<BacktestResponse> {
  const url = new URL(`api/backtest/${encodeURIComponent(symbol)}`, withSlash(base));
  url.searchParams.set("range", range);
  url.searchParams.set("strategy", strategy);
  return getJson<BacktestResponse>(url, `the ${symbol} backtest`, signal);
}

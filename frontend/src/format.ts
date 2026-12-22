import type { MarketStatus } from "./api";

const MARKET_TZ = "America/New_York";

const price = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
const signed = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4, signDisplay: "exceptZero" });
const percent = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
const clock = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, hour: "numeric", minute: "2-digit", second: "2-digit" });
const sessionTime = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, weekday: "short", hour: "numeric", minute: "2-digit" });
const sameDayTime = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, hour: "numeric", minute: "2-digit" });
const dayKey = new Intl.DateTimeFormat("en-CA", { timeZone: MARKET_TZ, year: "numeric", month: "2-digit", day: "2-digit" });

export const EMPTY = "·";

export function formatPrice(value: string | null): string {
  return value == null ? EMPTY : price.format(Number(value));
}

export function formatChange(value: string | null): string {
  return value == null ? EMPTY : signed.format(Number(value));
}

export function formatPercent(value: string | null): string {
  return value == null ? EMPTY : `${percent.format(Number(value))}%`;
}

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export function formatRatio(value: string | null, signed = true): string {
  if (value == null) return EMPTY;
  const pct = Number(value) * 100;
  return signed ? formatPercent(String(pct)) : `${Math.abs(pct).toFixed(2)}%`;
}

export function formatMoney(value: string | null): string {
  return value == null ? EMPTY : money.format(Number(value) || 0);
}

export function formatVolume(value: number | null): string {
  return value == null ? EMPTY : compact.format(value);
}

export function formatClock(iso: string | null): string {
  return iso == null ? EMPTY : clock.format(new Date(iso));
}

export function formatSession(status: MarketStatus | null, now: Date = new Date()): string {
  if (status?.market_open == null) return "Market hours unknown";
  const next = status.market_open ? status.next_close : status.next_open;
  const verb = status.market_open ? "closes" : "opens";
  const label = status.market_open ? "Market open" : "Market closed";
  if (next == null) return label;
  const at = new Date(next);
  const time = dayKey.format(at) === dayKey.format(now) ? sameDayTime.format(at) : sessionTime.format(at);
  return `${label}, ${verb} ${time} ET`;
}

export function trend(value: string | null): "up" | "down" | "flat" {
  if (value == null) return "flat";
  const n = Number(value);
  return n > 0 ? "up" : n < 0 ? "down" : "flat";
}

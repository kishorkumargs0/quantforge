import type { Candle } from "./api";

export interface ChartBar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface LinePoint {
  time: number;
  value: number;
}

const STEP_SECONDS: Record<string, number> = { "1Min": 60, "5Min": 300, "15Min": 900, "1Hour": 3600 };
const marketDay = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
const marketHour = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" });

function marketMidnight(time: number): number {
  const [y, m, d] = marketDay.format(time * 1000).split("-").map(Number);
  for (const hour of [4, 5]) {
    const candidate = Date.UTC(y, m - 1, d, hour) / 1000;
    if (Number(marketHour.format(candidate * 1000)) === 0) return candidate;
  }
  return Date.UTC(y, m - 1, d, 5) / 1000;
}

export function toChartBar(candle: Candle): ChartBar {
  return {
    time: Math.floor(Date.parse(candle.t) / 1000),
    open: Number(candle.o),
    high: Number(candle.h),
    low: Number(candle.l),
    close: Number(candle.c),
    volume: candle.v,
  };
}

export function sameBucket(a: number, b: number, timeframe: string): boolean {
  const step = STEP_SECONDS[timeframe];
  if (step) return Math.floor(a / step) === Math.floor(b / step);
  return marketDay.format(a * 1000) === marketDay.format(b * 1000);
}

function bucketTime(time: number, timeframe: string): number {
  const step = STEP_SECONDS[timeframe];
  return step ? Math.floor(time / step) * step : marketMidnight(time);
}

function sameBar(a: ChartBar, b: ChartBar): boolean {
  return a.time === b.time && a.open === b.open && a.high === b.high && a.low === b.low && a.close === b.close && a.volume === b.volume;
}

export function mergeLive(bars: ChartBar[], candle: Candle | null | undefined, timeframe: string, previous?: Candle | null): ChartBar[] {
  if (!candle) return bars;
  const live = toChartBar(candle);
  const prior = previous && previous.t === candle.t ? previous.v : 0;
  const addedVolume = Math.max(0, live.volume - prior);
  const last = bars.at(-1);

  if (last && sameBucket(live.time, last.time, timeframe)) {
    const merged =
      timeframe === "1Min"
        ? { ...live, time: last.time }
        : {
            ...last,
            high: Math.max(last.high, live.high),
            low: Math.min(last.low, live.low),
            close: live.close,
            volume: last.volume + addedVolume,
          };
    return sameBar(merged, last) ? bars : [...bars.slice(0, -1), merged];
  }

  if (last && live.time < last.time) return bars;
  return [...bars, { ...live, time: bucketTime(live.time, timeframe), volume: timeframe === "1Min" ? live.volume : addedVolume }];
}

export function onlyLastBarChanged(before: ChartBar[], after: ChartBar[]): boolean {
  const newest = after.at(-1);
  const shown = before.at(-1);
  if (!newest || !shown || newest.time < shown.time) return false;
  if (after.length !== before.length && after.length !== before.length + 1) return false;
  const i = after.length - 2;
  return i < 0 || (after[0] === before[0] && after[i] === before[i]);
}

export function movingAverage(bars: ChartBar[], length: number): LinePoint[] {
  const points: LinePoint[] = [];
  let sum = 0;
  bars.forEach((bar, i) => {
    sum += bar.close;
    if (i >= length) sum -= bars[i - length].close;
    if (i >= length - 1) points.push({ time: bar.time, value: sum / length });
  });
  return points;
}

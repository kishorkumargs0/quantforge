import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  TickMarkType,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type MouseEventParams,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";

import { CHART_RANGES, fetchBars, type Candle, type ChartRange, type StrategyInfo, type TradeSignal } from "../api";
import { mergeLive, movingAverage, onlyLastBarChanged, toChartBar, type ChartBar, type LinePoint } from "../chartData";
import { formatPrice, formatVolume } from "../format";
import { useSignals } from "../useStrategy";
import { StrategyPicker } from "./StrategyPicker";

const MARKET_TZ = "America/New_York";
const COLORS = {
  text: "#8ba2b1",
  grid: "#1c3241",
  up: "#3dbb88",
  down: "#e8615f",
  upVolume: "rgba(61, 187, 136, 0.35)",
  downVolume: "rgba(232, 97, 95, 0.35)",
  fast: "#6fa8dc",
  slow: "#c9cfd4",
};
const FAST = 20;
const SLOW = 50;
const REFRESH_MS: Record<ChartRange, number> = { "1D": 60_000, "5D": 60_000, "1M": 300_000, "6M": 300_000, "1Y": 300_000 };

const clock = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric" });
const month = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short" });
const year = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, year: "numeric" });
const intradayLabel = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const dailyLabel = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, weekday: "short", month: "short", day: "numeric", year: "numeric" });

function tickLabel(time: Time, type: TickMarkType): string {
  const at = (time as number) * 1000;
  switch (type) {
    case TickMarkType.Year:
      return year.format(at);
    case TickMarkType.Month:
      return month.format(at);
    case TickMarkType.DayOfMonth:
      return day.format(at);
    default:
      return clock.format(at);
  }
}

interface Series {
  chart: IChartApi;
  candles: ISeriesApi<"Candlestick">;
  volume: ISeriesApi<"Histogram">;
  fast: ISeriesApi<"Line">;
  slow: ISeriesApi<"Line">;
  markers: ISeriesMarkersPluginApi<Time>;
}

interface Mark extends TradeSignal {
  time: number;
}

interface Loaded {
  symbol: string;
  timeframe: string;
  bars: ChartBar[];
}

const asTime = (time: number) => time as UTCTimestamp;
const volumeBar = (bar: ChartBar) => ({ time: asTime(bar.time), value: bar.volume, color: bar.close >= bar.open ? COLORS.upVolume : COLORS.downVolume });
const priceBar = (bar: ChartBar) => ({ time: asTime(bar.time), open: bar.open, high: bar.high, low: bar.low, close: bar.close });
const linePoint = (point: LinePoint) => ({ time: asTime(point.time), value: point.value });

function averageAt(points: LinePoint[], time: number): number | null {
  for (let i = points.length - 1; i >= 0; i--) {
    if (points[i].time === time) return points[i].value;
    if (points[i].time < time) return null;
  }
  return null;
}

const NO_BARS: ChartBar[] = [];
const NO_MARKS: Mark[] = [];
const NO_STRATEGIES: StrategyInfo[] = [];

interface PriceChartProps {
  symbol: string;
  candle?: Candle | null;
  strategies?: StrategyInfo[];
}

export function PriceChart({ symbol, candle, strategies = NO_STRATEGIES }: PriceChartProps) {
  const container = useRef<HTMLDivElement>(null);
  const series = useRef<Series | null>(null);
  const shown = useRef<ChartBar[]>([]);
  const fitNext = useRef(false);
  const lastLive = useRef<Candle | null>(null);
  const liveNow = useRef<Candle | null | undefined>(candle);
  liveNow.current = candle;
  const [range, setRange] = useState<ChartRange>("1D");
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hoverTime, setHoverTime] = useState<number | null>(null);
  const [strategy, setStrategy] = useState<string | null>(null);
  const chosen = strategies.find((s) => s.name === strategy) ?? null;
  const { result: signalResult, error: signalError } = useSignals(symbol, range, chosen?.name ?? null, REFRESH_MS[range]);

  useEffect(() => {
    if (!container.current) return;
    const chart = createChart(container.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: COLORS.text, fontFamily: "IBM Plex Sans, system-ui, sans-serif" },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: COLORS.grid },
      timeScale: { borderColor: COLORS.grid, timeVisible: true, secondsVisible: false, tickMarkFormatter: tickLabel },
    });
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: COLORS.up,
      downColor: COLORS.down,
      borderVisible: false,
      wickUpColor: COLORS.up,
      wickDownColor: COLORS.down,
    });
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "", lastValueVisible: false, priceLineVisible: false });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    candles.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.25 } });
    const line = { lineWidth: 1 as const, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false };
    const fast = chart.addSeries(LineSeries, { ...line, color: COLORS.fast });
    const slow = chart.addSeries(LineSeries, { ...line, color: COLORS.slow });
    const markers = createSeriesMarkers(candles, []);

    const onMove = (param: MouseEventParams) => setHoverTime(param.time === undefined ? null : (param.time as number));
    chart.subscribeCrosshairMove(onMove);
    series.current = { chart, candles, volume, fast, slow, markers };
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      series.current = null;
      shown.current = [];
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let sent = 0;
    let applied = 0;
    const load = (fresh: boolean) => {
      const id = ++sent;
      return fetchBars(symbol, range, controller.signal)
        .then((res) => {
          if (controller.signal.aborted || id < applied) return;
          applied = id;
          fitNext.current ||= fresh;
          lastLive.current = liveNow.current ?? null;
          setLoaded({ symbol, timeframe: res.timeframe, bars: res.bars.map(toChartBar) });
          setError(null);
        })
        .catch((e: Error) => {
          if (!controller.signal.aborted && fresh) setError(e.message);
        });
    };

    lastLive.current = null;
    setLoaded(null);
    setError(null);
    load(true);
    const timer = setInterval(() => load(false), REFRESH_MS[range]);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [symbol, range]);

  useEffect(() => {
    if (!candle) return;
    const previous = lastLive.current;
    setLoaded((current) => (current && current.symbol === symbol ? { ...current, bars: mergeLive(current.bars, candle, current.timeframe, previous) } : current));
    lastLive.current = candle;
  }, [candle, symbol]);

  const bars = loaded?.symbol === symbol ? loaded.bars : NO_BARS;
  const fastLine = movingAverage(bars, FAST);
  const slowLine = movingAverage(bars, SLOW);

  useEffect(() => {
    const s = series.current;
    if (!s) return;
    const before = shown.current;
    if (bars === before && !fitNext.current) return;

    if (!fitNext.current && onlyLastBarChanged(before, bars)) {
      const last = bars[bars.length - 1];
      s.candles.update(priceBar(last));
      s.volume.update(volumeBar(last));
      if (fastLine.length) s.fast.update(linePoint(fastLine[fastLine.length - 1]));
      if (slowLine.length) s.slow.update(linePoint(slowLine[slowLine.length - 1]));
    } else {
      s.candles.setData(bars.map(priceBar));
      s.volume.setData(bars.map(volumeBar));
      s.fast.setData(fastLine.map(linePoint));
      s.slow.setData(slowLine.map(linePoint));
    }
    const label = loaded?.timeframe === "1Day" ? dailyLabel : intradayLabel;
    s.chart.applyOptions({ localization: { timeFormatter: (time: Time) => label.format((time as number) * 1000) } });
    if (fitNext.current && bars.length) {
      s.chart.timeScale().fitContent();
      fitNext.current = false;
    }
    shown.current = bars;
  }, [loaded]);

  const marks = useMemo(() => {
    if (!signalResult || bars.length === 0) return NO_MARKS;
    const times = new Set(bars.map((b) => b.time));
    return signalResult.signals
      .map((s) => ({ ...s, time: Math.floor(Date.parse(s.t) / 1000) }))
      .filter((m) => times.has(m.time))
      .sort((a, b) => a.time - b.time);
  }, [signalResult, bars]);

  useEffect(() => {
    const s = series.current;
    if (!s) return;
    s.markers.setMarkers(
      marks.map((m) =>
        m.side === "buy"
          ? { time: asTime(m.time), position: "belowBar" as const, shape: "arrowUp" as const, color: COLORS.up }
          : { time: asTime(m.time), position: "aboveBar" as const, shape: "arrowDown" as const, color: COLORS.down },
      ),
    );
  }, [marks]);

  const focus = (hoverTime !== null && bars.find((b) => b.time === hoverTime)) || bars.at(-1);
  const focusMark = hoverTime !== null ? marks.find((m) => m.time === hoverTime) : undefined;
  const note = chosen && strategyNote(chosen, marks, focusMark, bars.length > 0 ? (signalResult?.warmup ?? null) : null, signalError);
  const message = error ?? (loaded === null || loaded.symbol !== symbol ? "Loading price history." : bars.length === 0 ? `No ${range} price history for ${symbol} on the IEX feed.` : null);

  return (
    <section className="chart-panel" aria-label={`${symbol} price chart`}>
      <div className="chart-head">
        <h2>{symbol}</h2>
        {focus && (
          <dl className="chart-legend">
            <div><dt>O</dt><dd>{formatPrice(String(focus.open))}</dd></div>
            <div><dt>H</dt><dd>{formatPrice(String(focus.high))}</dd></div>
            <div><dt>L</dt><dd>{formatPrice(String(focus.low))}</dd></div>
            <div><dt>C</dt><dd className={focus.close >= focus.open ? "up" : "down"}>{formatPrice(String(focus.close))}</dd></div>
            <div><dt>Vol</dt><dd>{formatVolume(focus.volume)}</dd></div>
            <div className="ma-fast"><dt>MA {FAST}</dt><dd>{formatPrice(numberOrNull(averageAt(fastLine, focus.time)))}</dd></div>
            <div className="ma-slow"><dt>MA {SLOW}</dt><dd>{formatPrice(numberOrNull(averageAt(slowLine, focus.time)))}</dd></div>
          </dl>
        )}
        <StrategyPicker strategies={strategies} value={chosen?.name ?? null} onChange={setStrategy} />
        <div className="ranges" role="group" aria-label="Chart range">
          {CHART_RANGES.map((r) => (
            <button key={r} type="button" aria-pressed={r === range} onClick={() => setRange(r)}>
              {r}
            </button>
          ))}
        </div>
      </div>
      {note && <p className={signalError ? "chart-note error" : "chart-note"}>{note}</p>}
      <div className="chart-body">
        <div className="chart" ref={container} />
        {message && <p className={error ? "chart-message error" : "chart-message"}>{message}</p>}
      </div>
    </section>
  );
}

function strategyNote(chosen: StrategyInfo, marks: Mark[], focus: Mark | undefined, warmup: number | null, error: string | null): string {
  if (error) return error;
  if (warmup === null) return `Running ${chosen.title}.`;
  if (focus) return `${focus.side === "buy" ? "Buy" : "Sell"} at ${formatPrice(focus.price)}: ${focus.reason}`;
  if (marks.length === 0) return `No ${chosen.title} trades in this range. It needs ${warmup} bars before its first signal.`;
  const buys = marks.filter((m) => m.side === "buy").length;
  const sells = marks.length - buys;
  return `${chosen.title}: ${count(buys, "buy")} and ${count(sells, "sell")} in this range. Hover an arrow for the reason.`;
}

function count(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function numberOrNull(value: number | null): string | null {
  if (value === null) return null;
  return value.toFixed(Math.abs(value) >= 1 ? 2 : 4);
}

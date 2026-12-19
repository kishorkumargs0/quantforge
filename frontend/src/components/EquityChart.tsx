import { ColorType, LineSeries, createChart, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef } from "react";

import type { BacktestResponse } from "../api";
import { tickLabel, timeLabel } from "../chartTime";

const COLORS = { text: "#8ba2b1", grid: "#1c3241", strategy: "#6fa8dc", hold: "#c9cfd4" };
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: 0 });

export function EquityChart({ points, timeframe }: { points: BacktestResponse["equity"]; timeframe: string }) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!container.current) return;
    const chart = createChart(container.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: COLORS.text, fontFamily: "IBM Plex Sans, system-ui, sans-serif" },
      grid: { vertLines: { visible: false }, horzLines: { color: COLORS.grid } },
      rightPriceScale: { borderColor: COLORS.grid },
      timeScale: { borderColor: COLORS.grid, timeVisible: timeframe !== "1Day", secondsVisible: false, tickMarkFormatter: tickLabel },
      localization: { timeFormatter: timeLabel(timeframe) },
      handleScroll: false,
      handleScale: false,
    });
    const line = {
      lineWidth: 2 as const,
      priceLineVisible: false,
      lastValueVisible: true,
      priceFormat: { type: "custom" as const, formatter: (value: number) => dollars.format(value), minMove: 1 },
    };
    const hold = chart.addSeries(LineSeries, { ...line, lineWidth: 1, color: COLORS.hold });
    const strategy = chart.addSeries(LineSeries, { ...line, color: COLORS.strategy });
    const time = (t: string) => Math.floor(Date.parse(t) / 1000) as UTCTimestamp;
    hold.setData(points.map((p) => ({ time: time(p.t), value: Number(p.hold) })));
    strategy.setData(points.map((p) => ({ time: time(p.t), value: Number(p.v) })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points, timeframe]);

  return <div className="equity-chart" ref={container} />;
}

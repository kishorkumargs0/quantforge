import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Candle, StrategyInfo } from "../api";

const calls = vi.hoisted(() => ({ setData: [] as unknown[][], update: [] as unknown[], removed: 0, markers: [] as unknown[][], onMove: null as null | ((param: { time?: number }) => void) }));

type Timed = { time: number };

vi.mock("lightweight-charts", () => {
  const series = () => {
    let last = -Infinity;
    return {
      setData: (data: Timed[]) => {
        calls.setData.push(data);
        last = data.at(-1)?.time ?? -Infinity;
      },
      update: (point: Timed) => {
        if (point.time < last) throw new Error("Cannot update oldest data");
        last = point.time;
        calls.update.push(point);
      },
      priceScale: () => ({ applyOptions: () => {} }),
    };
  };
  return {
    CandlestickSeries: "candles",
    HistogramSeries: "histogram",
    LineSeries: "line",
    ColorType: { Solid: "solid" },
    CrosshairMode: { Normal: 0 },
    TickMarkType: { Year: 0, Month: 1, DayOfMonth: 2, Time: 3, TimeWithSeconds: 4 },
    createSeriesMarkers: () => ({
      setMarkers: (markers: unknown[]) => calls.markers.push(markers),
    }),
    createChart: () => ({
      addSeries: series,
      subscribeCrosshairMove: (fn: (param: { time?: number }) => void) => {
        calls.onMove = fn;
      },
      unsubscribeCrosshairMove: () => {},
      applyOptions: () => {},
      timeScale: () => ({ fitContent: () => {} }),
      remove: () => {
        calls.removed += 1;
      },
    }),
  };
});

const { PriceChart } = await import("./PriceChart");

const history = {
  symbol: "AAPL",
  range: "1D",
  timeframe: "1Min",
  bars: [
    { t: "2026-12-17T14:59:00+00:00", o: "189", h: "189.4", l: "188.9", c: "189.2", v: 900 },
    { t: "2026-12-17T15:00:00+00:00", o: "189.2", h: "189.6", l: "189.1", c: "189.5", v: 1200 },
  ],
};

function respond(body: unknown, status = 200) {
  return vi.fn().mockImplementation(async () => new Response(JSON.stringify(body), { status }));
}

describe("PriceChart", () => {
  beforeEach(() => {
    calls.setData = [];
    calls.update = [];
    calls.removed = 0;
    calls.markers = [];
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("loads history and shows the latest bar in the legend", async () => {
    vi.stubGlobal("fetch", respond(history));
    render(<PriceChart symbol="AAPL" />);

    expect(screen.getByText("Loading price history.")).toBeTruthy();
    await screen.findByText("189.50");
    expect(screen.getByText("1.2K")).toBeTruthy();
    expect(calls.setData.some((data) => data.length === 2)).toBe(true);
  });

  it("rounds moving averages like prices", async () => {
    const closes = [100.111, 100.222, 100.333, 100.444, 100.555, 100.666, 100.777, 100.888, 100.999, 101.111, 101.222, 101.333, 101.444, 101.555, 101.666, 101.777, 101.888, 101.999, 102.111, 102.222];
    const bars = closes.map((c, i) => ({ t: new Date(Date.UTC(2026, 11, 17, 15, i)).toISOString(), o: String(c), h: String(c), l: String(c), c: String(c), v: 10 }));
    vi.stubGlobal("fetch", respond({ ...history, bars }));
    render(<PriceChart symbol="AAPL" />);

    await screen.findByText("101.17");
  });

  it("loads a new range when a range button is pressed", async () => {
    const daily = { ...history, range: "6M", timeframe: "1Day", bars: [{ t: "2026-12-17T05:00:00+00:00", o: "180", h: "191", l: "179", c: "190.25", v: 41000000 }] };
    const fetchMock = vi.fn().mockImplementation(async (url: string) => new Response(JSON.stringify(String(url).includes("6M") ? daily : history)));
    vi.stubGlobal("fetch", fetchMock);
    render(<PriceChart symbol="AAPL" />);
    await screen.findByText("189.50");

    fireEvent.click(screen.getByRole("button", { name: "6M" }));

    await screen.findByText("190.25");
    expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("range=6M");
    expect(screen.getByRole("button", { name: "6M" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByText(/Body/)).toBeNull();
  });

  it("keeps the chart up when a background refresh fails", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = respond(history);
    vi.stubGlobal("fetch", fetchMock);
    render(<PriceChart symbol="AAPL" />);
    await screen.findByText("189.50");

    fetchMock.mockImplementation(async () => new Response("{}", { status: 503 }));
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));

    expect(screen.queryByText(/503/)).toBeNull();
    expect(screen.getByText("189.50")).toBeTruthy();
  });

  it("redraws instead of crashing when a refresh comes back older than the live bar", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = respond({ ...history, bars: [] });
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<PriceChart symbol="AAPL" />);
    await screen.findByText("No 1D price history for AAPL on the IEX feed.");

    const live: Candle = { t: "2026-12-17T15:02:00+00:00", o: "190", h: "190.5", l: "189.5", c: "190.25", v: 10 };
    await act(async () => rerender(<PriceChart symbol="AAPL" candle={live} />));
    await screen.findByText("190.25");

    fetchMock.mockImplementation(async () => new Response(JSON.stringify({ ...history, bars: [history.bars[0]] })));
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });

    await screen.findByText("189.20");
  });

  it("updates the last candle in place as live trades arrive", async () => {
    vi.stubGlobal("fetch", respond(history));
    const { rerender } = render(<PriceChart symbol="AAPL" />);
    await screen.findByText("189.50");
    const setDataCalls = calls.setData.length;

    const live: Candle = { t: "2026-12-17T15:00:00+00:00", o: "189.2", h: "189.9", l: "189.1", c: "189.8", v: 1500 };
    await act(async () => rerender(<PriceChart symbol="AAPL" candle={live} />));

    expect(screen.getByText("189.80")).toBeTruthy();
    expect(calls.setData.length).toBe(setDataCalls);
    expect(calls.update).toContainEqual({ time: Date.parse("2026-12-17T15:00:00Z") / 1000, open: 189.2, high: 189.9, low: 189.1, close: 189.8 });
  });

  it("explains why there is no chart", async () => {
    vi.stubGlobal("fetch", respond({ detail: "Alpaca returned 403 for AAPL price history." }, 502));
    render(<PriceChart symbol="AAPL" />);
    await screen.findByText("Alpaca returned 403 for AAPL price history.");
  });

  it("says when a range has no data", async () => {
    vi.stubGlobal("fetch", respond({ ...history, bars: [] }));
    render(<PriceChart symbol="AAPL" />);
    await screen.findByText("No 1D price history for AAPL on the IEX feed.");
  });

  describe("strategy signals", () => {
    const strategies: StrategyInfo[] = [
      { name: "sma_cross", title: "MA crossover", description: "Crossover.", params: { fast: "20", slow: "50" } },
      { name: "zscore", title: "Mean reversion", description: "Z-score.", params: { lookback: "20", entry: "-2", exit: "0" } },
    ];
    const signals = {
      symbol: "AAPL",
      range: "1D",
      timeframe: "1Min",
      strategy: "sma_cross",
      params: { fast: "20", slow: "50" },
      warmup: 50,
      signals: [{ t: "2026-12-17T15:00:00+00:00", side: "buy", price: "189.5", reason: "MA 20 crossed above MA 50" }],
    };
    const route = (overrides: { signals?: unknown; status?: number } = {}) =>
      vi.fn().mockImplementation(async (url: string) =>
        String(url).includes("/api/signals/")
          ? new Response(JSON.stringify(overrides.signals ?? signals), { status: overrides.status ?? 200 })
          : new Response(JSON.stringify(history)),
      );

    it("draws an arrow for each trade the chosen strategy would make", async () => {
      const fetchMock = route();
      vi.stubGlobal("fetch", fetchMock);
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");

      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });

      await screen.findByText("MA crossover: 1 buy and 0 sells in this range. Hover an arrow for the reason.");
      expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("/api/signals/AAPL?range=1D&strategy=sma_cross");
      expect(calls.markers.at(-1)).toEqual([{ time: Date.parse("2026-12-17T15:00:00Z") / 1000, position: "belowBar", shape: "arrowUp", color: "#3dbb88" }]);
    });

    it("shows the reason when the crosshair is on a trade", async () => {
      vi.stubGlobal("fetch", route());
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");
      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });
      await screen.findByText(/1 buy and 0 sells/);

      act(() => calls.onMove?.({ time: Date.parse("2026-12-17T15:00:00Z") / 1000 }));
      expect(screen.getByText("Buy at 189.50: MA 20 crossed above MA 50")).toBeTruthy();

      act(() => calls.onMove?.({ time: Date.parse("2026-12-17T14:59:00Z") / 1000 }));
      expect(screen.queryByText(/Buy at/)).toBeNull();
    });

    it("leaves out signals for bars the chart does not show", async () => {
      const elsewhere = { ...signals, signals: [{ ...signals.signals[0], t: "2026-12-17T16:00:00+00:00", side: "sell" }] };
      vi.stubGlobal("fetch", route({ signals: elsewhere }));
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");

      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });

      await screen.findByText("No MA crossover trades in this range. It needs 50 bars before its first signal.");
      expect(calls.markers.at(-1)).toEqual([]);
    });

    it("clears the arrows when signals are turned off", async () => {
      vi.stubGlobal("fetch", route());
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");
      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });
      await screen.findByText(/1 buy and 0 sells/);
      expect(calls.markers.at(-1)).toHaveLength(1);

      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "" } });

      await waitFor(() => expect(calls.markers.at(-1)).toEqual([]));
      expect(screen.queryByText(/MA crossover:/)).toBeNull();
    });

    it("draws arrows in time order even when the server sends them out of order", async () => {
      const pair = {
        ...signals,
        signals: [
          { t: "2026-12-17T15:00:00+00:00", side: "sell", price: "189.5", reason: "MA 20 crossed below MA 50" },
          { t: "2026-12-17T14:59:00+00:00", side: "buy", price: "189.2", reason: "MA 20 crossed above MA 50" },
        ],
      };
      vi.stubGlobal("fetch", route({ signals: pair }));
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");
      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });
      await screen.findByText(/1 buy and 1 sell/);
      expect((calls.markers.at(-1) as { shape: string }[]).map((m) => m.shape)).toEqual(["arrowUp", "arrowDown"]);
    });

    it("explains an empty result and a failed request", async () => {
      vi.stubGlobal("fetch", route({ signals: { ...signals, strategy: "zscore", warmup: 20, signals: [] } }));
      const { unmount } = render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");
      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "zscore" } });
      await screen.findByText("No Mean reversion trades in this range. It needs 20 bars before its first signal.");
      unmount();

      vi.stubGlobal("fetch", route({ signals: { detail: "Alpaca returned 429 for AAPL price history." }, status: 502 }));
      render(<PriceChart symbol="AAPL" strategies={strategies} />);
      await screen.findByText("189.50");
      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "sma_cross" } });
      await screen.findByText("Alpaca returned 429 for AAPL price history.");
    });

    it("reports the symbol, range and strategy on screen", async () => {
      vi.stubGlobal("fetch", route());
      const onSelectionChange = vi.fn();
      render(<PriceChart symbol="AAPL" strategies={strategies} onSelectionChange={onSelectionChange} />);
      await screen.findByText("189.50");
      expect(onSelectionChange).toHaveBeenLastCalledWith({ symbol: "AAPL", range: "1D", strategy: null });

      fireEvent.change(screen.getByLabelText("Signals"), { target: { value: "zscore" } });
      fireEvent.click(screen.getByRole("button", { name: "6M" }));

      expect(onSelectionChange).toHaveBeenLastCalledWith({ symbol: "AAPL", range: "6M", strategy: strategies[1] });
    });

    it("reports once per change even with an inline callback, and clears on unmount", async () => {
      vi.stubGlobal("fetch", route());
      const seen: unknown[] = [];
      const { rerender, unmount } = render(<PriceChart symbol="AAPL" strategies={strategies} onSelectionChange={(s) => seen.push(s)} />);
      await screen.findByText("189.50");
      const live: Candle = { t: "2026-12-17T15:00:00+00:00", o: "189.2", h: "189.9", l: "189.1", c: "189.8", v: 1500 };
      await act(async () => rerender(<PriceChart symbol="AAPL" candle={live} strategies={strategies} onSelectionChange={(s) => seen.push(s)} />));

      expect(seen).toEqual([{ symbol: "AAPL", range: "1D", strategy: null }]);
      unmount();
      expect(seen.at(-1)).toBeNull();
    });

    it("hides the picker when the server lists no strategies", async () => {
      vi.stubGlobal("fetch", respond(history));
      render(<PriceChart symbol="AAPL" />);
      await screen.findByText("189.50");
      expect(screen.queryByLabelText("Signals")).toBeNull();
    });
  });

  it("removes the chart when unmounted", async () => {
    vi.stubGlobal("fetch", respond(history));
    const { unmount } = render(<PriceChart symbol="AAPL" />);
    await screen.findByText("189.50");
    unmount();
    expect(calls.removed).toBe(1);
  });
});

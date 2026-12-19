import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { BacktestResponse, StrategyInfo } from "../api";

const drawn = vi.hoisted(() => ({ lines: [] as unknown[][], removed: 0 }));

vi.mock("lightweight-charts", () => ({
  ColorType: { Solid: "solid" },
  LineSeries: "line",
  TickMarkType: { Year: 0, Month: 1, DayOfMonth: 2, Time: 3, TimeWithSeconds: 4 },
  createChart: () => ({
    addSeries: () => ({ setData: (data: unknown[]) => drawn.lines.push(data) }),
    timeScale: () => ({ fitContent: () => {} }),
    remove: () => {
      drawn.removed += 1;
    },
  }),
}));

const { BacktestPanel } = await import("./BacktestPanel");

const crossover: StrategyInfo = { name: "sma_cross", title: "MA crossover", description: "", params: { fast: "20", slow: "50" } };

const result: BacktestResponse = {
  symbol: "AAPL",
  range: "1Y",
  timeframe: "1Day",
  strategy: "sma_cross",
  params: { fast: "20", slow: "50" },
  settings: { cash: "10000", slippage_bps: "5" },
  stats: {
    start_equity: "10000.00",
    final_equity: "11234.50",
    total_return: "0.123450",
    buy_hold_return: "0.201000",
    max_drawdown: "0.084000",
    trades: 2,
    wins: 1,
    win_rate: "0.500000",
    avg_trade_return: "0.051000",
    exposure: "0.610000",
    costs: "12.34",
  },
  equity: [
    { t: "2026-01-02T05:00:00+00:00", v: "10000.00", hold: "10000.00" },
    { t: "2026-01-05T05:00:00+00:00", v: "10100.00", hold: "10250.00" },
  ],
  trades: [
    { entry_t: "2026-02-03T05:00:00+00:00", entry_price: "180.09", shares: 55, exit_t: "2026-03-10T04:00:00+00:00", exit_price: "199.9", pnl: "1089.55", return_pct: "0.110000", entry_reason: "MA 20 crossed above MA 50", exit_reason: "MA 20 crossed below MA 50", open: false },
    { entry_t: "2026-05-04T04:00:00+00:00", entry_price: "205.1", shares: 50, exit_t: "2026-06-01T04:00:00+00:00", exit_price: "200", pnl: "-255.00", return_pct: "-0.024866", entry_reason: "MA 20 crossed above MA 50", exit_reason: "MA 20 crossed below MA 50", open: false },
    { entry_t: "2026-11-02T05:00:00+00:00", entry_price: "190", shares: 58, exit_t: null, exit_price: null, pnl: "400.20", return_pct: "0.036316", entry_reason: "MA 20 crossed above MA 50", exit_reason: null, open: true },
  ],
};

function respond(body: unknown, status = 200) {
  return vi.fn().mockImplementation(async () => new Response(JSON.stringify(body), { status }));
}

describe("BacktestPanel", () => {
  beforeEach(() => {
    drawn.lines = [];
    drawn.removed = 0;
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows the results next to buy and hold", async () => {
    const fetchMock = respond(result);
    vi.stubGlobal("fetch", fetchMock);
    render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);

    expect(screen.getByText("Running the backtest.")).toBeTruthy();
    await screen.findByText("+12.35%");
    expect(String(fetchMock.mock.calls[0][0])).toContain("/api/backtest/AAPL?range=1Y&strategy=sma_cross");

    const stat = (label: string) => screen.getByText(label, { selector: "dt" }).nextElementSibling?.textContent;
    expect(stat("Buy and hold")).toBe("+20.10%");
    expect(stat("Max drawdown")).toBe("8.40%");
    expect(stat("Final value")).toBe("$11,234.50");
    expect(stat("Closed trades")).toBe("2");
    expect(stat("Win rate")).toBe("50.00%");
    expect(stat("Time in market")).toBe("61.00%");
    expect(stat("Slippage paid")).toBe("$12.34");
    expect(screen.getByText(/starting with \$10,000\.00/)).toBeTruthy();
    expect(screen.getByText(/pays 0.05% slippage/)).toBeTruthy();
  });

  it("draws the strategy and buy and hold equity lines", async () => {
    vi.stubGlobal("fetch", respond(result));
    render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("+12.35%");

    expect(drawn.lines).toHaveLength(2);
    expect(drawn.lines.map((line) => (line as { value: number }[]).map((p) => p.value))).toEqual([
      [10000, 10250],
      [10000, 10100],
    ]);
  });

  it("lists the newest trade first and marks an open one", async () => {
    vi.stubGlobal("fetch", respond(result));
    render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("+12.35%");

    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual([
      "Nov 2, 2026 at $190.00",
      "May 4, 2026 at $205.10",
      "Feb 3, 2026 at $180.09",
    ]);
    expect(within(rows[0]).getByText("Still open")).toBeTruthy();
    expect(within(rows[1]).getByText("-$255.00").className).toBe("down");
  });

  it("shows a tiny loss that rounds to zero as flat, not red", async () => {
    vi.stubGlobal("fetch", respond({ ...result, stats: { ...result.stats, total_return: "-0.000001" } }));
    render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("+20.10%");
    const value = screen.getByText("Return", { selector: "dt" }).nextElementSibling!;
    expect([value.textContent, value.className]).toEqual(["0.00%", "flat"]);
  });

  it("explains an empty or failed backtest", async () => {
    vi.stubGlobal("fetch", respond({ ...result, trades: [] }));
    const { unmount } = render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("No trades in this range. Try a longer range or another strategy.");
    unmount();

    vi.stubGlobal("fetch", respond({ detail: "Alpaca returned 429 for AAPL price history." }, 502));
    render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("Alpaca returned 429 for AAPL price history.");
  });

  it("runs again when the range or strategy changes", async () => {
    const fetchMock = respond(result);
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<BacktestPanel symbol="AAPL" range="1Y" strategy={crossover} />);
    await screen.findByText("+12.35%");

    rerender(<BacktestPanel symbol="AAPL" range="6M" strategy={{ ...crossover, name: "zscore", title: "Mean reversion" }} />);

    expect(screen.getByText("Running the backtest.")).toBeTruthy();
    await screen.findByText("+12.35%");
    expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("range=6M&strategy=zscore");
  });
});

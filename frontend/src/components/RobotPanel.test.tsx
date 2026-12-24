import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RobotStatus, StrategyInfo } from "../api";
import { RobotPanel } from "./RobotPanel";

const strategies: StrategyInfo[] = [
  { name: "sma_cross", title: "MA crossover", description: "", params: {} },
  { name: "zscore", title: "Mean reversion", description: "", params: {} },
];

const off: RobotStatus = {
  available: true,
  enabled: false,
  warming: false,
  strategy: { name: "sma_cross", title: "MA crossover" },
  symbols: ["SPY", "NVDA"],
  market_open: true,
  blocks: [],
  orders: [],
  activity: [],
  unavailable_reason: null,
};

const on: RobotStatus = {
  ...off,
  enabled: true,
  activity: [
    { at: "2026-12-24T15:31:02+00:00", kind: "order", symbol: "NVDA", message: "Sent a market order to buy 49 shares at about $101.00." },
    { at: "2026-12-24T15:31:01+00:00", kind: "signal", symbol: "NVDA", message: "Buy signal: MA 20 crossed above MA 50." },
  ],
  orders: [
    {
      id: "qf-2",
      symbol: "NVDA",
      side: "buy",
      qty: 49,
      state: "filled",
      reference_price: "101",
      filled_qty: 49,
      filled_avg_price: "101.04",
      reason: "MA 20 crossed above MA 50",
      error: null,
      created_at: "2026-12-24T15:31:02+00:00",
      updated_at: "2026-12-24T15:31:03+00:00",
    },
    {
      id: "qf-1",
      symbol: "AAPL",
      side: "sell",
      qty: 10,
      state: "rejected",
      reference_price: "190",
      filled_qty: 0,
      filled_avg_price: null,
      reason: "MA 20 crossed below MA 50",
      error: "Alpaca refused the order (403): insufficient qty available for order",
      created_at: "2026-12-24T15:20:00+00:00",
      updated_at: null,
    },
  ],
};

function fakeClock() {
  let now = 10_000;
  vi.spyOn(performance, "now").mockImplementation(() => now);
  return (ms: number) => {
    now += ms;
  };
}

describe("RobotPanel", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"], now: new Date("2026-12-24T16:00:00Z") });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("starts only after a second, deliberate click, with the chosen strategy", () => {
    const onSwitch = vi.fn();
    render(<RobotPanel status={off} error={null} strategies={strategies} onSwitch={onSwitch} />);
    expect(screen.getByRole("status").textContent).toBe("Off");

    fireEvent.change(screen.getByLabelText("Strategy"), { target: { value: "zscore" } });
    const wait = fakeClock();
    fireEvent.click(screen.getByRole("button", { name: "Start robot" }));
    wait(100);
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start Mean reversion" }));
    expect(onSwitch).not.toHaveBeenCalled();
    wait(900);
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start Mean reversion" }), { detail: 2 });
    expect(onSwitch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start Mean reversion" }), { detail: 1 });
    expect(onSwitch).toHaveBeenCalledWith(true, "zscore");
  });

  it("forgets a first click after five seconds or when the strategy changes", () => {
    render(<RobotPanel status={off} error={null} strategies={strategies} onSwitch={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Start robot" }));
    act(() => vi.advanceTimersByTime(5_000));
    fireEvent.click(screen.getByRole("button", { name: "Start robot" }));
    expect(screen.getByRole("button", { name: "Confirm: start MA crossover" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Strategy"), { target: { value: "zscore" } });
    expect(screen.getByRole("button", { name: "Start robot" })).toBeTruthy();
  });

  it("can't start until the strategies have loaded", () => {
    render(<RobotPanel status={off} error={null} strategies={[]} onSwitch={() => {}} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/list of strategies hasn't loaded/)).toBeTruthy();
  });

  it("stops with one click and shows what it did", () => {
    const onSwitch = vi.fn();
    render(<RobotPanel status={on} error={null} strategies={strategies} onSwitch={onSwitch} />);

    expect(screen.getByRole("status").textContent).toBe("On: MA crossover");
    expect(screen.queryByLabelText("Strategy")).toBeNull();
    const activity = within(screen.getByRole("list", { name: "Robot activity" })).getAllByRole("listitem");
    expect(activity[0].textContent).toContain("NVDASent a market order to buy 49 shares at about $101.00.");

    const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
    expect(within(rows[0]).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      expect.stringMatching(/^10:31:02\sAM ET$/),
      "Buy 49 NVDA",
      "Filled",
      "49 at $101.04",
      "MA 20 crossed above MA 50",
    ]);
    expect(within(rows[1]).getByText("Alpaca refused the order (403): insufficient qty available for order")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Stop robot" }));
    expect(onSwitch).toHaveBeenCalledWith(false);
  });

  it("explains blocks, a closed market and an unavailable robot", () => {
    const blocked = { ...on, market_open: false, blocks: [{ reason: "unsafe_account", message: "Turn on no shorting for this Alpaca account." }] };
    const { rerender } = render(<RobotPanel status={blocked} error={null} strategies={strategies} onSwitch={() => {}} />);
    expect(screen.getByText("Turn on no shorting for this Alpaca account.")).toBeTruthy();
    expect(screen.getByText(/The market is closed, so signals are logged but not traded./)).toBeTruthy();

    rerender(<RobotPanel status={{ ...off, available: false, unavailable_reason: "The robot doesn't run on the test feed." }} error={null} strategies={strategies} onSwitch={() => {}} />);
    expect(screen.getByText("The robot doesn't run on the test feed.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("puts the date on anything that isn't from today", () => {
    vi.setSystemTime(new Date("2026-12-26T16:00:00Z"));
    render(<RobotPanel status={on} error={null} strategies={strategies} onSwitch={() => {}} />);
    expect(screen.getAllByText(/^Dec 24, 10:31:02\sAM ET$/)).toHaveLength(2);
  });

  it("shows warming up rather than on, in both the text and the color", () => {
    render(<RobotPanel status={{ ...on, warming: true }} error={null} strategies={strategies} onSwitch={() => {}} />);
    const state = screen.getByRole("status");
    expect(state.textContent).toBe("Warming up");
    expect(state.classList.contains("on")).toBe(false);
    expect(screen.getByRole("region").classList.contains("on")).toBe(false);
  });

  it("keeps stop working while a start is still being sent", () => {
    const onSwitch = vi.fn();
    const { rerender } = render(<RobotPanel status={off} error={null} pending="start" strategies={strategies} onSwitch={onSwitch} />);
    fireEvent.click(screen.getByRole("button", { name: "Stop robot" }));
    expect(onSwitch).toHaveBeenCalledWith(false);
    rerender(<RobotPanel status={on} error={null} pending="stop" strategies={strategies} onSwitch={onSwitch} />);
    expect((screen.getByRole("button", { name: "Stopping" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("marks the state as last seen when the server can't be reached", () => {
    const { rerender } = render(<RobotPanel status={on} error={null} online={false} strategies={strategies} onSwitch={() => {}} />);
    expect(screen.getByRole("status").textContent).toBe("Last seen: On: MA crossover");
    expect(screen.getByRole("status").classList.contains("on")).toBe(false);
    expect(screen.getByText(/the robot may still be trading/)).toBeTruthy();
    rerender(<RobotPanel status={off} error={null} online={false} strategies={strategies} onSwitch={() => {}} />);
    expect((screen.getByRole("button", { name: "Start robot" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

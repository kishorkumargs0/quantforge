import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RiskStatus } from "../api";
import { RiskPanel } from "./RiskPanel";
import { StatusBar } from "./StatusBar";

const status: RiskStatus = {
  mode: "paper",
  emergency_stop: { active: false, since: null },
  limits: { max_order_value: "5000.00", max_position_pct: "0.100000", max_exposure_pct: "0.500000", daily_loss_pct: "0.020000", max_positions: 5 },
  account: {
    equity: "100510.25",
    cash: "61250.40",
    last_equity: "100000.00",
    day_change: "-1650.25",
    day_change_pct: "-0.016502",
    exposure: "30000.00",
    exposure_pct: "0.298477",
    positions: 2,
    trading_blocked: false,
    updated_at: "2026-12-21T15:00:00+00:00",
  },
  account_error: null,
  buy_blocks: [],
  max_buy: { NVDA: { shares: 38, price: "130.5", value: "4959.00" }, AAPL: null },
};

function meter(label: string) {
  const el = screen.getByRole("meter", { name: label });
  return { now: Number(el.getAttribute("aria-valuenow")), max: Number(el.getAttribute("aria-valuemax")), level: el.className, width: (el.firstElementChild as HTMLElement).style.width };
}

function clock() {
  let now = 10_000;
  vi.spyOn(performance, "now").mockImplementation(() => now);
  return (ms: number) => {
    now += ms;
  };
}

describe("RiskPanel", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows the account against each limit", () => {
    render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={() => {}} />);

    expect(screen.getByText("$100,510.25")).toBeTruthy();
    expect(screen.getByText("-$1,650.25 (-1.65%)").className).toBe("down");
    expect(screen.getByText("29.85% of 50%")).toBeTruthy();
    expect(screen.getByText("1.65% of 2% stop")).toBeTruthy();
    expect(screen.getByText("2 of 5")).toBeTruthy();
    expect(meter("Daily loss").level).toContain("near");
    expect(meter("Daily loss").now).toBe(83);
    expect(screen.getByRole("meter", { name: "Stocks held" }).getAttribute("aria-valuetext")).toBe("2 of 5");
    expect(meter("Invested").level).toContain("ok");
    expect(meter("Invested").width).toBe(`${(0.298477 / 0.5) * 100}%`);
    expect(screen.getByText("Largest buy the risk limits allow for NVDA right now: 38 shares ($4,959.00).")).toBeTruthy();
    expect(screen.getByText(/Limits: \$5,000.00 per order, 10% of equity per stock, 50% invested at most, 2% daily loss stop, 5 stocks at once/)).toBeTruthy();
  });

  it("explains a missing price and every reason buys are blocked", () => {
    const { rerender } = render(<RiskPanel status={status} error={null} symbol="AAPL" onEmergencyStop={() => {}} />);
    expect(screen.getByText("No fresh price for AAPL, so the robot won't trade it right now.")).toBeTruthy();

    const blocked = { ...status, buy_blocks: [{ reason: "daily_loss", message: "The account is down 2% today." }] };
    rerender(<RiskPanel status={blocked} error={null} symbol="AAPL" onEmergencyStop={() => {}} />);
    expect(screen.getByText("The account is down 2% today.")).toBeTruthy();
    expect(screen.queryByText(/Largest buy/)).toBeNull();
  });

  it("asks for a second click before stopping and forgets after five seconds", () => {
    vi.useFakeTimers();
    const onStop = vi.fn();
    render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={onStop} />);

    fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
    expect(onStop).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(5_000));
    expect(screen.getByRole("button", { name: "Emergency stop" })).toBeTruthy();

    const wait = clock();
    fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
    wait(1_000);
    fireEvent.click(screen.getByRole("button", { name: "Confirm emergency stop" }));
    expect(onStop).toHaveBeenCalledWith(true);
  });

  it("ignores a double click or a confirm that comes too fast", () => {
    const onStop = vi.fn();
    render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={onStop} />);

    const wait = clock();
    fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }), { detail: 1 });
    wait(100);
    fireEvent.click(screen.getByRole("button", { name: "Confirm emergency stop" }), { detail: 1 });
    wait(900);
    fireEvent.click(screen.getByRole("button", { name: "Confirm emergency stop" }), { detail: 2 });
    expect(onStop).not.toHaveBeenCalled();
  });

  it("disables the button while the change is being sent", () => {
    render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={() => {}} pending />);
    expect((screen.getByRole("button", { name: "Sending" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("disarms when the server reports a different stop state", () => {
    const { rerender } = render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Emergency stop" }));
    const stopped = { ...status, emergency_stop: { active: true, since: "2026-12-21T19:15:00+00:00" } };
    rerender(<RiskPanel status={stopped} error={null} symbol="NVDA" onEmergencyStop={() => {}} />);
    expect(screen.getByRole("button", { name: "Turn off emergency stop" })).toBeTruthy();
  });

  it("warns that the numbers are old when the server is offline", () => {
    render(<RiskPanel status={status} error={null} symbol="NVDA" onEmergencyStop={() => {}} online={false} />);
    expect(screen.getByText("The server is offline. These numbers are from Dec 21, 10:00 AM ET.")).toBeTruthy();
  });

  it("shows unknown instead of a full bar when a number is unreadable", () => {
    const broken = { ...status, account: { ...status.account!, exposure_pct: "oops" } };
    render(<RiskPanel status={broken} error={null} symbol="NVDA" onEmergencyStop={() => {}} />);
    const el = screen.getByRole("meter", { name: "Invested" });
    expect([el.getAttribute("aria-valuetext"), el.getAttribute("aria-valuenow"), el.className]).toEqual(["unknown", "0", "meter-track unknown"]);
  });

  it("shows when the stop is on and offers to resume", () => {
    const onStop = vi.fn();
    const stopped = {
      ...status,
      emergency_stop: { active: true, since: "2026-12-21T19:15:00+00:00" },
      buy_blocks: [{ reason: "emergency_stop", message: "The emergency stop is on. No new orders go out until it is turned off." }],
    };
    render(<RiskPanel status={stopped} error={null} symbol="NVDA" onEmergencyStop={onStop} />);

    expect(screen.getByRole("alert").textContent).toBe("Emergency stop is on since Dec 21, 2:15 PM ET. No new orders go out.");
    expect(screen.queryByText(/until it is turned off/)).toBeNull();
    expect(screen.queryByText(/Largest buy/)).toBeNull();
    const wait = clock();
    fireEvent.click(screen.getByRole("button", { name: "Turn off emergency stop" }));
    wait(1_000);
    fireEvent.click(screen.getByRole("button", { name: "Confirm: resume trading" }));
    expect(onStop).toHaveBeenCalledWith(false);
  });

  it("explains a missing account or a failed refresh", () => {
    const { rerender } = render(<RiskPanel status={null} error="The server answered 500 for the risk status." symbol="NVDA" onEmergencyStop={() => {}} />);
    expect(screen.getByText("The server answered 500 for the risk status.")).toBeTruthy();

    rerender(<RiskPanel status={{ ...status, account: null, account_error: "Alpaca returned 403 for the account." }} error={null} symbol="NVDA" onEmergencyStop={() => {}} />);
    expect(screen.getByText("Alpaca returned 403 for the account.")).toBeTruthy();
    expect(screen.queryByRole("meter")).toBeNull();
  });
});

describe("StatusBar mode badge", () => {
  afterEach(cleanup);

  it("always says which money is at stake", () => {
    const { rerender } = render(<StatusBar connection="open" status={null} mode="paper" />);
    expect(screen.getByText("Paper trading")).toBeTruthy();
    rerender(<StatusBar connection="open" status={null} mode="live" />);
    expect(screen.getByText("Live money").className).toBe("mode live");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("QuantForge");
    rerender(<StatusBar connection="open" status={null} />);
    expect(screen.queryByText(/Paper trading|Live money/)).toBeNull();
  });
});

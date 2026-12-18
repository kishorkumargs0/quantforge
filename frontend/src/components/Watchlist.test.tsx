import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SymbolView } from "../api";
import { Watchlist } from "./Watchlist";

const aapl: SymbolView = {
  symbol: "AAPL",
  last: "189.12",
  last_size: 50,
  bid: "189.1",
  bid_size: 3,
  ask: "189.13",
  ask_size: 2,
  spread: "0.03",
  prev_close: "187.3",
  change: "1.82",
  change_pct: "0.97",
  open: "187.5",
  high: "190.25",
  low: "186.8",
  volume: 1200000,
  updated_at: "2026-12-16T15:59:59-05:00",
  received_at: "2026-12-16T20:59:59Z",
  stale: false,
};

describe("Watchlist", () => {
  afterEach(cleanup);

  it("renders a row per symbol with formatted values", () => {
    render(<Watchlist order={["AAPL", "SPY"]} symbols={{ AAPL: aapl, SPY: { ...aapl, symbol: "SPY", change: "-2", change_pct: "-0.33", stale: true } }} ticks={{}} />);

    expect(screen.getAllByRole("row")).toHaveLength(3);
    const row = screen.getByRole("row", { name: /AAPL/ });
    expect(within(row).getByText("189.12")).toBeTruthy();
    expect(within(row).getByText("+1.82").className).toContain("up");
    expect(within(row).getByText("+0.97%")).toBeTruthy();
    expect(within(row).getByText("1.2M")).toBeTruthy();
    expect(within(row).getByText("3:59:59 PM")).toBeTruthy();
    expect(within(row).getByRole("img").getAttribute("aria-label")).toBe("67% of today's range");

    const spy = screen.getByRole("row", { name: /SPY/ });
    expect(spy.className).toBe("stale");
    expect(within(spy).getByText("stale")).toBeTruthy();
    expect(within(spy).getByText("-2.00").className).toContain("down");
  });

  it("restarts the flash animation on each new price move", () => {
    const { container, rerender } = render(<Watchlist order={["AAPL"]} symbols={{ AAPL: aapl }} ticks={{ AAPL: { direction: "up", seq: 1 } }} />);
    const first = container.querySelector(".last");
    expect(first?.className).toContain("tick-up");

    rerender(<Watchlist order={["AAPL"]} symbols={{ AAPL: aapl }} ticks={{ AAPL: { direction: "up", seq: 2 } }} />);
    const second = container.querySelector(".last");
    expect(second?.className).toContain("tick-up");
    expect(second).not.toBe(first);
  });

  it("selects a symbol when its name is clicked", () => {
    const onSelect = vi.fn();
    render(<Watchlist order={["AAPL", "SPY"]} symbols={{ AAPL: aapl, SPY: { ...aapl, symbol: "SPY" } }} ticks={{}} selected="AAPL" onSelect={onSelect} />);

    expect(screen.getByRole("button", { name: "AAPL" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "SPY" }).getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("row", { name: /AAPL/ }).className).toContain("selected");

    fireEvent.click(screen.getByRole("button", { name: "SPY" }));
    expect(onSelect).toHaveBeenCalledWith("SPY");
  });

  it("dims the whole table while the server is unreachable", () => {
    const { container } = render(<Watchlist order={["AAPL"]} symbols={{ AAPL: aapl }} ticks={{}} offline />);
    expect(container.querySelector(".table-wrap")?.className).toContain("offline");
  });

  it("leaves the range bar out when the day range is unknown", () => {
    render(<Watchlist order={["AAPL"]} symbols={{ AAPL: { ...aapl, high: null, low: null } }} ticks={{}} />);
    expect(screen.queryByRole("img")).toBeNull();
  });
});

import { describe, expect, it } from "vitest";

import { EMPTY, formatChange, formatMoney, formatPercent, formatPrice, formatRatio, formatSession, formatVolume, trend } from "./format";
import type { MarketStatus } from "./api";

const status = (overrides: Partial<MarketStatus>): MarketStatus => ({
  stream: "live",
  feed: "iex",
  market_open: false,
  next_open: null,
  next_close: null,
  ...overrides,
});

describe("number formatting", () => {
  it("shows prices with at least two decimals", () => {
    expect(formatPrice("189.1")).toBe("189.10");
    expect(formatPrice("1234.5")).toBe("1,234.50");
    expect(formatPrice("0.1234")).toBe("0.1234");
    expect(formatPrice(null)).toBe(EMPTY);
  });

  it("signs changes but not zero", () => {
    expect(formatChange("1.82")).toBe("+1.82");
    expect(formatChange("-0.5")).toBe("-0.50");
    expect(formatChange("0")).toBe("0.00");
    expect(formatPercent("0.97")).toBe("+0.97%");
    expect(formatPercent(null)).toBe(EMPTY);
  });

  it("compacts volume", () => {
    expect(formatVolume(1200000)).toBe("1.2M");
    expect(formatVolume(950)).toBe("950");
    expect(formatVolume(null)).toBe(EMPTY);
  });

  it("classifies the direction of a change", () => {
    expect(trend("1.2")).toBe("up");
    expect(trend("-0.01")).toBe("down");
    expect(trend("0")).toBe("flat");
    expect(trend(null)).toBe("flat");
  });
});

describe("formatSession", () => {
  const now = new Date("2026-12-16T18:00:00-05:00");

  it("says when a closed market opens next", () => {
    expect(formatSession(status({ market_open: false, next_open: "2026-12-17T09:30:00-05:00" }), now)).toBe(
      "Market closed, opens Thu 9:30 AM ET",
    );
  });

  it("drops the weekday when the next event is today", () => {
    const morning = new Date("2026-12-16T10:00:00-05:00");
    expect(formatSession(status({ market_open: true, next_close: "2026-12-16T16:00:00-05:00" }), morning)).toBe(
      "Market open, closes 4:00 PM ET",
    );
  });

  it("admits when market hours are unknown", () => {
    expect(formatSession(null)).toBe("Market hours unknown");
    expect(formatSession(status({ market_open: null }))).toBe("Market hours unknown");
  });
});

describe("formatRatio and formatMoney", () => {
  it("turns fractions into percentages", () => {
    expect(formatRatio("0.1234")).toBe("+12.34%");
    expect(formatRatio("-0.05")).toBe("-5.00%");
    expect(formatRatio("0.084", false)).toBe("8.40%");
    expect(formatRatio(null)).toBe("·");
  });

  it("formats dollars", () => {
    expect(formatMoney("11234.5")).toBe("$11,234.50");
    expect(formatMoney("-255")).toBe("-$255.00");
    expect(formatMoney(null)).toBe("·");
  });
});

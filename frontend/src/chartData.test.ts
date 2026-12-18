import { describe, expect, it } from "vitest";

import type { Candle } from "./api";
import { mergeLive, movingAverage, onlyLastBarChanged, sameBucket, toChartBar, type ChartBar } from "./chartData";

const at = (iso: string) => Date.parse(iso) / 1000;

function bar(iso: string, close: number, volume = 100): ChartBar {
  return { time: at(iso), open: 100, high: Math.max(100, close), low: Math.min(100, close), close, volume };
}

function candle(iso: string, o: string, h: string, l: string, c: string, v: number): Candle {
  return { t: iso, o, h, l, c, v };
}

describe("toChartBar", () => {
  it("converts server strings to chart numbers in UTC seconds", () => {
    expect(toChartBar(candle("2026-12-17T15:00:00+00:00", "189.1", "189.5", "189", "189.25", 1200))).toEqual({
      time: at("2026-12-17T15:00:00Z"),
      open: 189.1,
      high: 189.5,
      low: 189,
      close: 189.25,
      volume: 1200,
    });
  });
});

describe("sameBucket", () => {
  it("groups minutes into 5 minute and hourly buckets", () => {
    expect(sameBucket(at("2026-12-17T15:04:00Z"), at("2026-12-17T15:00:00Z"), "5Min")).toBe(true);
    expect(sameBucket(at("2026-12-17T15:05:00Z"), at("2026-12-17T15:00:00Z"), "5Min")).toBe(false);
    expect(sameBucket(at("2026-12-17T15:59:00Z"), at("2026-12-17T15:00:00Z"), "1Hour")).toBe(true);
  });

  it("groups daily bars by New York date", () => {
    expect(sameBucket(at("2026-12-17T20:59:00Z"), at("2026-12-17T05:00:00Z"), "1Day")).toBe(true);
    expect(sameBucket(at("2026-12-18T01:00:00Z"), at("2026-12-17T05:00:00Z"), "1Day")).toBe(true);
    expect(sameBucket(at("2026-12-18T05:00:00Z"), at("2026-12-17T05:00:00Z"), "1Day")).toBe(false);
  });
});

describe("mergeLive", () => {
  const history = [bar("2026-12-17T14:59:00Z", 100), bar("2026-12-17T15:00:00Z", 101, 300)];

  it("returns the same array when there is no live candle or nothing changed", () => {
    expect(mergeLive(history, null, "1Min")).toBe(history);
    const same = candle("2026-12-17T15:00:00+00:00", "100", "101", "100", "101", 300);
    expect(mergeLive(history, same, "1Min")).toBe(history);
  });

  it("replaces the current minute on a 1 minute chart", () => {
    const merged = mergeLive(history, candle("2026-12-17T15:00:00+00:00", "100", "102", "99", "101.5", 450), "1Min");
    expect(merged).toHaveLength(2);
    expect(merged[0]).toBe(history[0]);
    expect(merged[1]).toMatchObject({ high: 102, low: 99, close: 101.5, volume: 450 });
  });

  it("appends a new minute", () => {
    const merged = mergeLive(history, candle("2026-12-17T15:01:00+00:00", "101", "101", "101", "101", 20), "1Min");
    expect(merged.map((b) => b.time)).toEqual([at("2026-12-17T14:59:00Z"), at("2026-12-17T15:00:00Z"), at("2026-12-17T15:01:00Z")]);
  });

  it("ignores a live candle older than the chart", () => {
    expect(mergeLive(history, candle("2026-12-17T14:30:00+00:00", "1", "1", "1", "1", 1), "1Min")).toBe(history);
  });

  it("adds only new volume to a 5 minute bucket as the live minute grows", () => {
    const five = [bar("2026-12-17T15:00:00Z", 101, 1000)];
    const first = candle("2026-12-17T15:02:00+00:00", "101", "103", "101", "102", 40);
    const grown = candle("2026-12-17T15:02:00+00:00", "101", "103", "98", "99", 70);

    const once = mergeLive(five, first, "5Min", null);
    expect(once[0]).toMatchObject({ time: at("2026-12-17T15:00:00Z"), open: 100, high: 103, low: 100, close: 102, volume: 1040 });

    const twice = mergeLive(once, grown, "5Min", first);
    expect(twice[0]).toMatchObject({ high: 103, low: 98, close: 99, volume: 1070 });
  });

  it("starts a new bucket at the bucket boundary", () => {
    const five = [bar("2026-12-17T15:00:00Z", 101, 1000)];
    const merged = mergeLive(five, candle("2026-12-17T15:07:00+00:00", "99", "99.5", "98.5", "99", 15), "5Min");
    expect(merged[1]).toEqual({ time: at("2026-12-17T15:05:00Z"), open: 99, high: 99.5, low: 98.5, close: 99, volume: 15 });
  });
});

describe("movingAverage", () => {
  it("averages closes once enough bars exist", () => {
    const bars = [1, 2, 3, 4, 5].map((c, i) => ({ time: i, open: c, high: c, low: c, close: c, volume: 0 }));
    expect(movingAverage(bars, 3)).toEqual([
      { time: 2, value: 2 },
      { time: 3, value: 3 },
      { time: 4, value: 4 },
    ]);
    expect(movingAverage(bars.slice(0, 2), 3)).toEqual([]);
  });
});

describe("mergeLive on a daily chart", () => {
  it("starts a new day at midnight in New York", () => {
    const days = [bar("2026-12-16T05:00:00Z", 101, 50000)];
    const merged = mergeLive(days, candle("2026-12-17T14:31:00+00:00", "102", "102", "102", "102", 300), "1Day");
    expect(merged[1].time).toBe(at("2026-12-17T05:00:00Z"));
  });

  it("uses the summer offset for New York midnight", () => {
    const days = [bar("2026-07-15T04:00:00Z", 101, 50000)];
    const merged = mergeLive(days, candle("2026-07-16T13:31:00+00:00", "102", "102", "102", "102", 300), "1Day");
    expect(merged[1].time).toBe(at("2026-07-16T04:00:00Z"));
  });
});

describe("onlyLastBarChanged", () => {
  const a = bar("2026-12-17T15:00:00Z", 100);
  const b = bar("2026-12-17T15:01:00Z", 101);
  const c = bar("2026-12-17T15:02:00Z", 102);

  it("allows an in-place update when the newest bar changed or one was added", () => {
    expect(onlyLastBarChanged([a, b], [a, { ...b, close: 103 }])).toBe(true);
    expect(onlyLastBarChanged([a, b], [a, b, c])).toBe(true);
    expect(onlyLastBarChanged([b], [{ ...b, close: 99 }])).toBe(true);
  });

  it("redraws when the newest bar is older than what is on screen", () => {
    expect(onlyLastBarChanged([c], [b])).toBe(false);
    expect(onlyLastBarChanged([a, c], [a, b])).toBe(false);
  });

  it("redraws when history was replaced or nothing was shown", () => {
    expect(onlyLastBarChanged([a, b], [{ ...a }, b, c])).toBe(false);
    expect(onlyLastBarChanged([], [a])).toBe(false);
    expect(onlyLastBarChanged([a], [])).toBe(false);
  });
});

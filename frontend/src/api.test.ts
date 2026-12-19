import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchBacktest, fetchBars, fetchSignals, fetchStrategies, marketSocketUrl } from "./api";

describe("marketSocketUrl", () => {
  it("uses ws for http and wss for https", () => {
    expect(marketSocketUrl("http://localhost:5173")).toBe("ws://localhost:5173/ws/market");
    expect(marketSocketUrl("https://100.64.0.2:8000/")).toBe("wss://100.64.0.2:8000/ws/market");
  });

  it("keeps a path prefix", () => {
    expect(marketSocketUrl("https://example.com/quantforge")).toBe("wss://example.com/quantforge/ws/market");
  });
});

describe("fetchBars", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("requests the range for the symbol", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ symbol: "BRK.B", range: "5D", timeframe: "5Min", bars: [] })));
    vi.stubGlobal("fetch", fetchMock);

    const res = await fetchBars("BRK.B", "5D", undefined, "http://localhost:5173");

    expect(String(fetchMock.mock.calls[0][0])).toBe("http://localhost:5173/api/bars/BRK.B?range=5D");
    expect(res.timeframe).toBe("5Min");
  });

  it("surfaces the server's explanation when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Alpaca returned 403 for AAPL price history." }), { status: 502 })));
    await expect(fetchBars("AAPL", "1D", undefined, "http://x")).rejects.toThrow("Alpaca returned 403");
  });

  it("falls back to the status code when the error has no body", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("oops", { status: 500 })));
    await expect(fetchBars("AAPL", "1D", undefined, "http://x")).rejects.toThrow("The server answered 500 for AAPL price history.");
  });
});

describe("strategy requests", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks for signals with the symbol, range and strategy", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ signals: [] })));
    vi.stubGlobal("fetch", fetchMock);
    await fetchSignals("BRK.B", "6M", "zscore", undefined, "http://localhost:5173");
    expect(String(fetchMock.mock.calls[0][0])).toBe("http://localhost:5173/api/signals/BRK.B?range=6M&strategy=zscore");
  });

  it("explains a failed signals request", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("nope", { status: 500 })));
    await expect(fetchSignals("AAPL", "1D", "sma_cross", undefined, "http://x")).rejects.toThrow("The server answered 500 for AAPL signals.");
  });

  it("asks for a backtest with the symbol, range and strategy", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ trades: [] })));
    vi.stubGlobal("fetch", fetchMock);
    await fetchBacktest("AAPL", "1Y", "sma_cross", undefined, "http://localhost:5173");
    expect(String(fetchMock.mock.calls[0][0])).toBe("http://localhost:5173/api/backtest/AAPL?range=1Y&strategy=sma_cross");
  });

  it("returns an empty list when the strategy list is malformed", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ oops: true }))));
    expect(await fetchStrategies(undefined, "http://x")).toEqual([]);
  });
});

import { describe, expect, it } from "vitest";

import type { MarketStatus, ServerMessage, SymbolView } from "./api";
import { initialMarket, marketReducer, type MarketData } from "./marketReducer";

const status: MarketStatus = { stream: "live", feed: "iex", market_open: true, next_open: null, next_close: null };

function view(symbol: string, last: string | null): SymbolView {
  return {
    symbol,
    last,
    last_size: null,
    bid: null,
    bid_size: null,
    ask: null,
    ask_size: null,
    spread: null,
    prev_close: null,
    change: null,
    change_pct: null,
    open: null,
    high: null,
    low: null,
    volume: null,
    updated_at: null,
    received_at: null,
    stale: false,
  };
}

function snapshot(...symbols: SymbolView[]): MarketData {
  return marketReducer(initialMarket, { type: "message", message: { type: "snapshot", status, symbols } });
}

describe("marketReducer", () => {
  it("loads a snapshot in server order", () => {
    const state = snapshot(view("SPY", "600"), view("AAPL", "189"));
    expect(state.order).toEqual(["SPY", "AAPL"]);
    expect(state.status).toEqual(status);
    expect(state.symbols.AAPL.last).toBe("189");
  });

  it("records the direction of each price move", () => {
    let state = snapshot(view("AAPL", "189"), view("SPY", "600"));
    state = marketReducer(state, { type: "message", message: { type: "update", symbols: [view("AAPL", "189.5"), view("SPY", "599")] } });
    expect(state.ticks.AAPL).toEqual({ direction: "up", seq: 1 });
    expect(state.ticks.SPY).toEqual({ direction: "down", seq: 1 });

    state = marketReducer(state, { type: "message", message: { type: "update", symbols: [view("AAPL", "190")] } });
    expect(state.ticks.AAPL).toEqual({ direction: "up", seq: 2 });
  });

  it("does not flash when the price is unchanged or unknown", () => {
    let state = snapshot(view("AAPL", null));
    state = marketReducer(state, { type: "message", message: { type: "update", symbols: [view("AAPL", "189")] } });
    state = marketReducer(state, { type: "message", message: { type: "update", symbols: [view("AAPL", "189")] } });
    expect(state.ticks.AAPL).toBeUndefined();
  });

  it("adds symbols it has not seen before", () => {
    let state = snapshot(view("AAPL", "189"));
    state = marketReducer(state, { type: "message", message: { type: "update", symbols: [view("NVDA", "140")] } });
    expect(state.order).toEqual(["AAPL", "NVDA"]);
  });

  it("ignores message types it does not know", () => {
    const state = snapshot(view("AAPL", "189"));
    const unknown = { type: "ping" } as unknown as ServerMessage;
    expect(marketReducer(state, { type: "message", message: unknown })).toBe(state);
  });

  it("tracks the server connection and stream status", () => {
    let state = marketReducer(initialMarket, { type: "connection", connection: "closed" });
    expect(state.connection).toBe("closed");
    state = marketReducer(state, { type: "message", message: { type: "status", status: { ...status, stream: "reconnecting" } } });
    expect(state.status?.stream).toBe("reconnecting");
  });
});

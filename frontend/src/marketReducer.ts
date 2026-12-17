import type { MarketStatus, ServerMessage, SymbolView } from "./api";

export type Connection = "connecting" | "open" | "closed";
export type Direction = "up" | "down";

export interface Tick {
  direction: Direction;
  seq: number;
}

export interface MarketData {
  connection: Connection;
  status: MarketStatus | null;
  order: string[];
  symbols: Record<string, SymbolView>;
  ticks: Record<string, Tick>;
}

export type MarketAction = { type: "connection"; connection: Connection } | { type: "message"; message: ServerMessage };

export const initialMarket: MarketData = {
  connection: "connecting",
  status: null,
  order: [],
  symbols: {},
  ticks: {},
};

function direction(before: string | null | undefined, after: string | null): Direction | null {
  if (before == null || after == null) return null;
  const diff = Number(after) - Number(before);
  if (diff > 0) return "up";
  if (diff < 0) return "down";
  return null;
}

export function marketReducer(state: MarketData, action: MarketAction): MarketData {
  if (action.type === "connection") {
    return { ...state, connection: action.connection };
  }

  const message = action.message;
  switch (message.type) {
    case "snapshot":
      return {
        ...state,
        status: message.status,
        order: message.symbols.map((s) => s.symbol),
        symbols: Object.fromEntries(message.symbols.map((s) => [s.symbol, s])),
        ticks: {},
      };
    case "status":
      return { ...state, status: message.status };
    case "update": {
      const symbols = { ...state.symbols };
      const ticks = { ...state.ticks };
      const order = [...state.order];
      for (const view of message.symbols) {
        const moved = direction(symbols[view.symbol]?.last, view.last);
        if (moved) ticks[view.symbol] = { direction: moved, seq: (ticks[view.symbol]?.seq ?? 0) + 1 };
        if (!(view.symbol in symbols)) order.push(view.symbol);
        symbols[view.symbol] = view;
      }
      return { ...state, symbols, ticks, order };
    }
    default:
      return state;
  }
}

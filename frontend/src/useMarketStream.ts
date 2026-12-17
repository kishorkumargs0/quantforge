import { useEffect, useReducer } from "react";

import { marketSocketUrl, type ServerMessage } from "./api";
import { initialMarket, marketReducer, type MarketData } from "./marketReducer";

const MAX_RETRY_MS = 30_000;

export function retryDelay(attempt: number, random: () => number = Math.random): number {
  return 500 + random() * Math.min(MAX_RETRY_MS, 1000 * 2 ** attempt);
}

export function useMarketStream(url: string = marketSocketUrl()): MarketData {
  const [state, dispatch] = useReducer(marketReducer, initialMarket);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    let stopped = false;

    const connect = () => {
      if (attempt === 0) dispatch({ type: "connection", connection: "connecting" });
      socket = new WebSocket(url);
      socket.onopen = () => {
        dispatch({ type: "connection", connection: "open" });
      };
      socket.onmessage = (event) => {
        const message = JSON.parse(event.data) as ServerMessage;
        if (message.type === "snapshot") attempt = 0;
        dispatch({ type: "message", message });
      };
      socket.onclose = () => {
        if (stopped) return;
        dispatch({ type: "connection", connection: "closed" });
        retry = setTimeout(connect, retryDelay(attempt));
        attempt += 1;
      };
    };

    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      socket?.close();
    };
  }, [url]);

  return state;
}

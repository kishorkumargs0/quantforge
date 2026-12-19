import { useEffect, useState } from "react";

import { fetchBacktest, type BacktestResponse, type ChartRange } from "./api";

export interface BacktestState {
  result: BacktestResponse | null;
  error: string | null;
}

const EMPTY: BacktestState = { result: null, error: null };

export function useBacktest(symbol: string, range: ChartRange, strategy: string): BacktestState {
  const key = `${symbol}|${range}|${strategy}`;
  const [state, setState] = useState<BacktestState & { key: string | null }>({ ...EMPTY, key: null });

  useEffect(() => {
    const controller = new AbortController();
    fetchBacktest(symbol, range, strategy, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setState({ key, result, error: null });
      })
      .catch((e: Error) => {
        if (!controller.signal.aborted) setState({ key, result: null, error: e.message });
      });
    return () => controller.abort();
  }, [key, symbol, range, strategy]);

  return state.key === key ? { result: state.result, error: state.error } : EMPTY;
}

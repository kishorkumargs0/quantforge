import { useEffect, useState } from "react";

import { fetchSignals, fetchStrategies, type ChartRange, type SignalsResponse, type StrategyInfo } from "./api";

export function useStrategies(online = true): StrategyInfo[] {
  const [strategies, setStrategies] = useState<StrategyInfo[]>([]);
  const missing = strategies.length === 0;
  useEffect(() => {
    if (!online || !missing) return;
    const controller = new AbortController();
    fetchStrategies(controller.signal)
      .then(setStrategies)
      .catch(() => {});
    return () => controller.abort();
  }, [online, missing]);
  return strategies;
}

export interface SignalsState {
  result: SignalsResponse | null;
  error: string | null;
}

const EMPTY: SignalsState = { result: null, error: null };

export function useSignals(symbol: string, range: ChartRange, strategy: string | null, refreshMs: number): SignalsState {
  const key = strategy ? `${symbol}|${range}|${strategy}` : null;
  const [state, setState] = useState<SignalsState & { key: string | null }>({ ...EMPTY, key: null });

  useEffect(() => {
    if (!key || !strategy) return;
    const controller = new AbortController();
    let sent = 0;
    let applied = 0;
    const load = () => {
      const id = ++sent;
      fetchSignals(symbol, range, strategy, controller.signal)
        .then((result) => {
          if (controller.signal.aborted || id < applied) return;
          applied = id;
          setState({ key, result, error: null });
        })
        .catch((e: Error) => {
          if (controller.signal.aborted || id < applied) return;
          setState((current) => (current.key === key && current.result ? current : { key, result: null, error: e.message }));
        });
    };
    load();
    const timer = setInterval(load, refreshMs);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [key, symbol, range, strategy, refreshMs]);

  return state.key === key && key ? { result: state.result, error: state.error } : EMPTY;
}

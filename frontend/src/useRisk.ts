import { useCallback, useEffect, useRef, useState } from "react";

import { fetchRisk, setEmergencyStop, type RiskStatus } from "./api";

const REFRESH_MS = 15_000;

export interface RiskState {
  status: RiskStatus | null;
  error: string | null;
  pending: boolean;
  setStop: (active: boolean) => Promise<void>;
}

export function useRisk(online = true): RiskState {
  const [status, setStatus] = useState<RiskStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const version = useRef(0);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const asked = version.current;
    try {
      const next = await fetchRisk(signal);
      if (asked !== version.current) return;
      setStatus(next);
      setError(null);
    } catch (e) {
      if (!signal?.aborted && asked === version.current) setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    if (!online) return;
    const controller = new AbortController();
    refresh(controller.signal);
    const timer = setInterval(() => refresh(controller.signal), REFRESH_MS);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [online, refresh]);

  const setStop = useCallback(
    async (active: boolean) => {
      version.current += 1;
      const asked = version.current;
      setPending(true);
      try {
        const next = await setEmergencyStop(active);
        if (asked === version.current) {
          version.current += 1;
          setStatus(next);
          setError(null);
        }
      } catch (e) {
        setError((e as Error).message);
        version.current += 1;
        await refresh();
        setError((current) => current ?? (e as Error).message);
      } finally {
        setPending(false);
      }
    },
    [refresh],
  );

  return { status, error, pending, setStop };
}

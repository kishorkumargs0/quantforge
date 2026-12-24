import { useCallback, useEffect, useRef, useState } from "react";

import { fetchRobot, switchRobot, type RobotStatus } from "./api";

const REFRESH_MS = 5_000;

export type RobotSwitch = "start" | "stop";

export interface RobotState {
  status: RobotStatus | null;
  error: string | null;
  pending: RobotSwitch | null;
  setEnabled: (enabled: boolean, strategy?: string) => Promise<void>;
}

export function useRobot(online = true): RobotState {
  const [status, setStatus] = useState<RobotStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [switchError, setSwitchError] = useState<string | null>(null);
  const [pending, setPending] = useState<RobotSwitch | null>(null);
  const version = useRef(0);
  const switches = useRef(0);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const asked = version.current;
    try {
      const next = await fetchRobot(signal);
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

  const setEnabled = useCallback(
    async (enabled: boolean, strategy?: string) => {
      switches.current += 1;
      const mine = switches.current;
      version.current += 1;
      setPending(enabled ? "start" : "stop");
      setSwitchError(null);
      try {
        const next = await switchRobot(enabled, strategy);
        if (mine !== switches.current) return;
        version.current += 1;
        setStatus(next);
        setError(null);
      } catch (e) {
        if (mine !== switches.current) return;
        version.current += 1;
        setSwitchError((e as Error).message);
        await refresh();
      } finally {
        if (mine === switches.current) setPending(null);
      }
    },
    [refresh],
  );

  return { status, error: switchError ?? error, pending, setEnabled };
}

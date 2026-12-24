import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useRobot } from "./useRobot";

const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)));
const base = { available: true, enabled: false, warming: false, strategy: null, symbols: [], market_open: true, blocks: [], orders: [], activity: [], unavailable_reason: null };
const answer = (body: object, status = 200) => new Response(JSON.stringify(body), { status });

function held() {
  let release: (r: Response) => void = () => {};
  const response = new Promise<Response>((resolve) => (release = resolve));
  return { response, release };
}

describe("useRobot", () => {
  let polls: (() => Response | Promise<Response>)[];
  let switches: (() => Response | Promise<Response>)[];
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    polls = [];
    switches = [];
    fetchMock = vi.fn(async (_url: URL, init?: RequestInit) => {
      const queue = init?.method === "POST" ? switches : polls;
      return queue.length > 0 ? queue.shift()!() : answer(base);
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("polls every five seconds and stops when it unmounts", async () => {
    const { unmount } = renderHook(() => useRobot(true));
    await settle();
    act(() => vi.advanceTimersByTime(5_000));
    await settle();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    unmount();
    vi.advanceTimersByTime(20_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("ignores a poll that started before the switch", async () => {
    const poll = held();
    polls.push(() => poll.response);
    switches.push(() => answer({ ...base, warming: true }));

    const { result } = renderHook(() => useRobot(true));
    await act(() => result.current.setEnabled(true, "zscore"));
    expect(result.current.status?.warming).toBe(true);
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "POST", body: '{"enabled":true,"strategy":"zscore"}' });

    poll.release(answer(base));
    await settle();
    expect(result.current.status?.warming).toBe(true);
  });

  it("ignores a poll that started while the switch was being sent", async () => {
    const poll = held();
    const post = held();
    polls.push(() => answer(base), () => poll.response);
    switches.push(() => post.response);

    const { result } = renderHook(() => useRobot(true));
    await settle();
    act(() => void result.current.setEnabled(true));
    expect(result.current.pending).toBe("start");
    act(() => vi.advanceTimersByTime(5_000));
    post.release(answer({ ...base, enabled: true }));
    await settle();
    poll.release(answer(base));
    await settle();
    expect(result.current.status?.enabled).toBe(true);
    expect(result.current.pending).toBeNull();
  });

  it("lets a stop win over a start that answers late", async () => {
    const start = held();
    switches.push(() => start.response, () => answer({ ...base, symbols: ["SPY"] }));

    const { result } = renderHook(() => useRobot(true));
    await settle();
    act(() => void result.current.setEnabled(true));
    await act(() => result.current.setEnabled(false));
    start.release(answer({ ...base, enabled: true }));
    await settle();
    expect(result.current.status).toMatchObject({ enabled: false, symbols: ["SPY"] });
    expect(result.current.pending).toBeNull();
  });

  it("keeps a refused switch's explanation on screen and shows the real state", async () => {
    polls.push(() => answer(base), () => answer({ ...base, enabled: true }));
    switches.push(() => answer({ detail: "The robot doesn't run on the test feed." }, 409));

    const { result } = renderHook(() => useRobot(true));
    await settle();
    await act(() => result.current.setEnabled(true));
    expect(result.current.status?.enabled).toBe(true);
    act(() => vi.advanceTimersByTime(5_000));
    await settle();
    expect(result.current.error).toBe("The robot doesn't run on the test feed.");

    await act(() => result.current.setEnabled(false));
    expect(result.current.error).toBeNull();
  });

  it("explains a switch that timed out", async () => {
    switches.push(() => Promise.reject(new DOMException("signal timed out", "TimeoutError")));
    const { result } = renderHook(() => useRobot(true));
    await settle();
    await act(() => result.current.setEnabled(true));
    expect(result.current.error).toBe("The server didn't answer in time. Check the robot's state before trying again.");
    expect(fetchMock.mock.calls[1][1].signal).toBeInstanceOf(AbortSignal);
  });
});

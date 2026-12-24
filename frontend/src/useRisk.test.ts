import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useRisk } from "./useRisk";

const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)));

const base = { mode: "paper", emergency_stop: { active: false, since: null }, buy_blocks: [], max_buy: {} };

describe("useRisk", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("loads the status, polls it, and sends emergency stop changes", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = vi.fn().mockImplementation(async (_url: URL, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(JSON.stringify({ ...base, emergency_stop: { active: JSON.parse(String(init.body)).active, since: "2026-12-21T19:15:00+00:00" } }))
        : new Response(JSON.stringify(base)),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useRisk(true));
    await settle();
    expect(result.current.status?.mode).toBe("paper");

    act(() => vi.advanceTimersByTime(15_000));
    await settle();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await act(() => result.current.setStop(true));
    expect(result.current.status?.emergency_stop.active).toBe(true);
    const [url, init] = fetchMock.mock.calls.at(-1)!;
    expect(String(url)).toContain("/api/risk/emergency-stop");
    expect(init).toMatchObject({ method: "POST", body: '{"active":true}' });
  });

  it("ignores a poll that started while the emergency stop was being sent", async () => {
    let releasePoll: (r: Response) => void = () => {};
    let releasePost: (r: Response) => void = () => {};
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => new Response(JSON.stringify(base)))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (releasePost = resolve)))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (releasePoll = resolve)));
    vi.stubGlobal("fetch", fetchMock);
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });

    const { result } = renderHook(() => useRisk(true));
    await settle();
    act(() => void result.current.setStop(true));
    act(() => vi.advanceTimersByTime(15_000));
    releasePost(new Response(JSON.stringify({ ...base, emergency_stop: { active: true, since: "2026-12-21T19:15:00+00:00" } })));
    await settle();
    releasePoll(new Response(JSON.stringify(base)));
    await settle();
    expect(result.current.status?.emergency_stop.active).toBe(true);
  });

  it("never lets an older poll overwrite an emergency stop change", async () => {
    let releasePoll: (r: Response) => void = () => {};
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => new Response(JSON.stringify(base)))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (releasePoll = resolve)))
      .mockImplementationOnce(async () => new Response(JSON.stringify({ ...base, emergency_stop: { active: true, since: "2026-12-21T19:15:00+00:00" } })));
    vi.stubGlobal("fetch", fetchMock);
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });

    const { result } = renderHook(() => useRisk(true));
    await settle();
    act(() => vi.advanceTimersByTime(15_000));
    await act(() => result.current.setStop(true));
    expect(result.current.status?.emergency_stop.active).toBe(true);

    releasePoll(new Response(JSON.stringify(base)));
    await settle();
    expect(result.current.status?.emergency_stop.active).toBe(true);
  });

  it("shows the server's real state and the error when a change fails", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => new Response(JSON.stringify(base)))
      .mockImplementationOnce(async () => {
        throw new TypeError("Failed to fetch");
      })
      .mockImplementationOnce(async () => new Response(JSON.stringify({ ...base, emergency_stop: { active: true, since: null } })));
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useRisk(true));
    await settle();
    await act(() => result.current.setStop(true));

    expect(result.current.status?.emergency_stop.active).toBe(true);
    expect(result.current.error).toBe("Failed to fetch");
    expect(result.current.pending).toBe(false);
  });

  it("waits while the server is offline and reports failures", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 500 }));
    vi.stubGlobal("fetch", fetchMock);

    const { result, rerender } = renderHook(({ online }) => useRisk(online), { initialProps: { online: false } });
    expect(fetchMock).not.toHaveBeenCalled();

    rerender({ online: true });
    await waitFor(() => expect(result.current.error).toBe("The server answered 500 for the risk status."));

    await act(() => result.current.setStop(true));
    expect(result.current.error).toBe("The server answered 500 for the risk status.");
  });
});

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { retryDelay, useMarketStream } from "./useMarketStream";

class FakeSocket {
  static all: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  closed = false;

  constructor(public url: string) {
    FakeSocket.all.push(this);
  }

  close() {
    this.closed = true;
  }

  open() {
    this.onopen?.();
  }

  send(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }

  drop() {
    this.onclose?.();
  }
}

const snapshot = {
  type: "snapshot",
  status: { stream: "live", feed: "iex", market_open: true, next_open: null, next_close: null },
  symbols: [],
};

describe("retryDelay", () => {
  it("waits at least half a second and caps the random part at 30 seconds", () => {
    expect(retryDelay(0, () => 0)).toBe(500);
    expect(retryDelay(0, () => 1)).toBe(1500);
    expect(retryDelay(3, () => 1)).toBe(8500);
    expect(retryDelay(20, () => 1)).toBe(30500);
  });
});

describe("useMarketStream", () => {
  beforeEach(() => {
    FakeSocket.all = [];
    vi.useFakeTimers();
    vi.spyOn(Math, "random").mockReturnValue(1);
    vi.stubGlobal("WebSocket", FakeSocket);
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("loads the snapshot and reconnects after the server drops", () => {
    const { result } = renderHook(() => useMarketStream("ws://test/ws/market"));
    const first = FakeSocket.all[0];
    act(() => {
      first.open();
      first.send(snapshot);
    });
    expect(result.current.connection).toBe("open");
    expect(result.current.status?.stream).toBe("live");

    act(() => first.drop());
    expect(result.current.connection).toBe("closed");
    expect(FakeSocket.all).toHaveLength(1);

    act(() => vi.advanceTimersByTime(1500));
    expect(FakeSocket.all).toHaveLength(2);
  });

  it("keeps backing off when sockets open but never deliver a snapshot", () => {
    renderHook(() => useMarketStream("ws://test/ws/market"));
    for (const wait of [1500, 2500, 4500]) {
      const socket = FakeSocket.all.at(-1)!;
      act(() => {
        socket.open();
        socket.drop();
      });
      const count = FakeSocket.all.length;
      act(() => vi.advanceTimersByTime(wait - 1));
      expect(FakeSocket.all).toHaveLength(count);
      act(() => vi.advanceTimersByTime(1));
      expect(FakeSocket.all).toHaveLength(count + 1);
    }
  });

  it("stays offline between retries instead of flickering back to connecting", () => {
    const { result } = renderHook(() => useMarketStream("ws://test/ws/market"));
    act(() => FakeSocket.all[0].drop());
    act(() => vi.advanceTimersByTime(1500));
    expect(FakeSocket.all).toHaveLength(2);
    expect(result.current.connection).toBe("closed");
  });

  it("closes the socket and stops retrying on unmount", () => {
    const { unmount } = renderHook(() => useMarketStream("ws://test/ws/market"));
    const socket = FakeSocket.all[0];
    unmount();
    expect(socket.closed).toBe(true);
    act(() => socket.drop());
    act(() => vi.advanceTimersByTime(60_000));
    expect(FakeSocket.all).toHaveLength(1);
  });
});

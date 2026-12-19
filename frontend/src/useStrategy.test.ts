import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useStrategies } from "./useStrategy";

const list = { strategies: [{ name: "sma_cross", title: "MA crossover", description: "", params: {} }] };

describe("useStrategies", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("waits for the server and tries again once it is back", async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError("Failed to fetch")).mockImplementation(async () => new Response(JSON.stringify(list)));
    vi.stubGlobal("fetch", fetchMock);

    const { result, rerender } = renderHook(({ online }) => useStrategies(online), { initialProps: { online: true } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(result.current).toEqual([]);

    rerender({ online: false });
    rerender({ online: true });

    await waitFor(() => expect(result.current.map((s) => s.name)).toEqual(["sma_cross"]));
    rerender({ online: false });
    rerender({ online: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

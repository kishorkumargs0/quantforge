import { describe, expect, it } from "vitest";

import { marketSocketUrl } from "./api";

describe("marketSocketUrl", () => {
  it("uses ws for http and wss for https", () => {
    expect(marketSocketUrl("http://localhost:5173")).toBe("ws://localhost:5173/ws/market");
    expect(marketSocketUrl("https://100.64.0.2:8000/")).toBe("wss://100.64.0.2:8000/ws/market");
  });

  it("keeps a path prefix", () => {
    expect(marketSocketUrl("https://example.com/quantforge")).toBe("wss://example.com/quantforge/ws/market");
  });
});

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const backend = process.env.QUANTFORGE_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": backend,
      "/ws": { target: backend.replace(/^http/, "ws"), ws: true },
    },
  },
  test: {
    environment: "jsdom",
  },
});

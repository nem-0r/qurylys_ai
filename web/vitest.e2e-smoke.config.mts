import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({
  resolve: base.resolve,
  test: { environment: "jsdom", include: ["scripts/e2e-fallback.test.ts"], reporters: ["verbose"], testTimeout: 240_000 },
});

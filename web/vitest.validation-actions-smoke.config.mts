import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({
  resolve: base.resolve,
  test: { environment: "jsdom", include: ["scripts/validation-actions-live.test.ts"], reporters: ["verbose"], testTimeout: 45_000 },
});

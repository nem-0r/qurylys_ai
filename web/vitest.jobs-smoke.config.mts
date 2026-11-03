import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({
  resolve: base.resolve,
  test: { environment: "node", include: ["scripts/jobs-live.test.ts"], reporters: ["verbose"], testTimeout: 60_000 },
});

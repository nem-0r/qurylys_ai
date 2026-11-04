import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({
  resolve: base.resolve,
  test: { environment: "node", include: ["scripts/projects-live.test.ts"], reporters: ["verbose"], testTimeout: 30_000 },
});

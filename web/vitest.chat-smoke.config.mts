import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";

export default defineConfig({
  resolve: base.resolve,
  test: {
    environment: "node",
    include: ["scripts/chat-live.test.ts"],
    testTimeout: 15_000,
    reporters: ["verbose"],
  },
});

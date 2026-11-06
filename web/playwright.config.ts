import { defineConfig } from "@playwright/test";
import { localStack } from "./e2e/local-stack.mjs";

const stack = localStack();
export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 15_000 },
  outputDir: ".smoke/playwright/results",
  reporter: [["list"], ["html", { outputFolder: ".smoke/playwright/report", open: "never" }]],
  use: {
    baseURL: stack.baseURL,
    channel: process.env.PLAYWRIGHT_CHANNEL || "chrome",
    viewport: { width: 1440, height: 1000 },
    locale: "ru-RU",
    serviceWorkers: "block",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: process.env.QURYLYS_E2E_EXISTING_SERVER === "true" ? undefined : {
    command: `npm run build && npm run start -- --hostname 127.0.0.1 --port ${stack.port}`,
    url: stack.baseURL,
    reuseExistingServer: false,
    timeout: 180_000,
    env: { NEXT_PUBLIC_USE_MOCKS: "false", QURYLYS_API_URL: stack.upstream, QURYLYS_NEXT_DIST_DIR: ".next-e2e" },
  },
});

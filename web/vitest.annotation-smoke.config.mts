import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({ resolve: base.resolve, test: { environment: "jsdom", include: ["scripts/annotation-control-live.test.ts", "scripts/annotation-task-refresh-live.test.ts", "scripts/annotation-disputes-refresh-live.test.ts", "scripts/annotation-task-navigation-live.test.ts", "scripts/annotation-boq-live.test.ts", "scripts/annotation-metrics-live.test.ts", "scripts/annotation-evidence-live.test.ts", "scripts/annotation-workspace-live.test.ts"], reporters: ["verbose"], testTimeout: 15000 } });

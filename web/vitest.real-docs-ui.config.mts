import { defineConfig } from "vitest/config";
import base from "./vitest.config.mts";
export default defineConfig({ resolve: base.resolve, test: { environment: "node", include: ["scripts/real-docs-ui-live.test.ts", "scripts/real-docs-pdf-focus-live.test.ts"], reporters: ["verbose"] } });

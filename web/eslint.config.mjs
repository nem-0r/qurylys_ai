import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
export default defineConfig([
  ...nextVitals,
  ...nextTs,
  globalIgnores([".next/**", ".next-*/**", ".smoke/**", "playwright-report/**", "test-results/**", "public/pdf.worker.min.mjs", "next-env.d.ts"]),
]);

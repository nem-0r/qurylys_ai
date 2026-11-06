import type { NextConfig } from "next";
const config: NextConfig = {
  // Isolate verification builds from a currently served production build.
  distDir: process.env.QURYLYS_NEXT_DIST_DIR || ".next",
  poweredByHeader: false,
  devIndicators: false,
};
export default config;

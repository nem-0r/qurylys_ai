import type { NextConfig } from "next";
const researchBackend = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"
).replace(/\/$/, "");
const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  async rewrites() {
    return [
      {
        source: "/api/v1/research/:path*",
        destination: `${researchBackend}/api/v1/research/:path*`,
      },
    ];
  },
};
export default config;

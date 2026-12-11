import type { NextConfig } from "next";

const origin = process.env.VERCEL === "1" ? "" : (process.env.RELAY_API_ORIGIN ?? "http://127.0.0.1:8000");
const config: NextConfig = {
  output: process.env.RELAY_STANDALONE === "1" ? "standalone" : undefined,
  experimental: { proxyTimeout: 900_000 },
  poweredByHeader: false,
  async rewrites() {
    return { beforeFiles: origin ? [{ source: "/api/v1/:path*", destination: origin + "/api/v1/:path*" }] : [] };
  },
};
export default config;

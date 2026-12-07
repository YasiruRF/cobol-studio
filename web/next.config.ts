import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // The /api proxy defaults to 30 s; an EDGECASE run may use the API's whole 120 s budget (RUN_BUDGET_S).
    proxyTimeout: 130_000,
  },
  turbopack: {
    // Repo root, so web can import ../contracts/examples fixtures.
    root: path.join(__dirname, ".."),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // Browser calls /api/* ; dev server proxies to FastAPI (backend/). Override with API_URL.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.API_URL ?? "http://127.0.0.1:8000"}/api/:path*` }];
  },
};

export default nextConfig;

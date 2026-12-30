import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // The browser only talks to this site, so the visitor cookie stays on one site.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  devIndicators: false, // the round badge would cover the text field on a phone
  agentRules: false,
  experimental: {
    agentUpgrade: false,
    proxyTimeout: 120_000, // an answer that needs a retry takes up to a minute, and the normal limit is 30 seconds
  },
};

export default config;

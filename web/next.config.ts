import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false, // the round badge would cover the text field on a phone
  agentRules: false,
  experimental: {
    agentUpgrade: false,
    proxyTimeout: 120_000, // how long proxy.ts waits for the backend. Vercel has the same limit and ignores this line
  },
};

export default config;

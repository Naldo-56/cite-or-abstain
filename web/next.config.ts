import type { NextConfig } from "next";

// For a site served under a sub-path, as on GitHub Pages: BASE_PATH=/cite-or-abstain
const basePath = process.env.BASE_PATH ?? "";

const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  basePath,
  env: { BASE_PATH: basePath },
  agentRules: false,
  experimental: { globalNotFound: true },
};

export default config;

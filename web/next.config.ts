import type { NextConfig } from "next";

// For a site served under a sub-path, as on GitHub Pages: PAGES_BASE_PATH=/cite-or-abstain
const basePath = process.env.PAGES_BASE_PATH ?? "";

const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  basePath,
  env: { BASE_PATH: basePath },
  agentRules: false,
  experimental: { globalNotFound: true, turbopackFileSystemCacheForBuild: false },
};

export default config;

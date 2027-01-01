import { defineConfig, devices } from "@playwright/test";
import { url } from "./tests/e2e/sites.ts";

export default defineConfig({
  testDir: "tests/e2e",
  forbidOnly: !!process.env.CI,
  fullyParallel: true,
  workers: 2,
  reporter: "list",
  use: { ...devices["Desktop Chrome"], baseURL: url("sub") },
  webServer: {
    command: "node tests/e2e/serve.ts",
    // The last one to start listening.
    url: url("perfect"),
    timeout: 300_000,
    reuseExistingServer: false,
  },
});

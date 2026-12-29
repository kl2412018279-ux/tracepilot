import { defineConfig } from "@playwright/test";

// Runs against a started stack (`make up`). Demo faults are global, so tests run one at a time.
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 20_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    actionTimeout: 15_000,
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    viewport: { width: 1360, height: 900 },
    deviceScaleFactor: process.env.SCREENSHOTS ? 2 : 1,
    trace: "retain-on-failure",
  },
});

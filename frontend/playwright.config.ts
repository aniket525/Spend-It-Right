import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 120_000,
  expect: {
    timeout: 30_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [
    ["list"],
    ["json", { outputFile: "tests/e2e/artifacts/results.json" }],
  ],
  use: {
    channel: "chrome",
    headless: true,
    acceptDownloads: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "v1-off",
      use: {
        baseURL: "http://127.0.0.1:15173",
      },
      metadata: {
        mode: "v1",
        v2Enabled: false,
      },
    },
    {
      name: "v2-on",
      use: {
        baseURL: "http://127.0.0.1:15174",
      },
      metadata: {
        mode: "v2",
        v2Enabled: true,
      },
    },
  ],
});

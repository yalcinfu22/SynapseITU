import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:3100";

export default defineConfig({
  testDir: "../tests/frontend/e2e",
  testMatch: "**/*.spec.ts",
  tsconfig: "./tsconfig.json",
  forbidOnly: !!process.env.CI,
  reporter: "line",
  use: { baseURL, browserName: "chromium" },
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3100",
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    timeout: 90_000,
  },
});

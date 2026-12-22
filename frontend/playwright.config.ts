import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:3100";
const server = process.env.PLAYWRIGHT_PRODUCTION === "1" ? "start" : "dev";

export default defineConfig({
  testDir: "../tests/frontend/e2e",
  testMatch: "**/*.spec.ts",
  testIgnore: "**/*.live.spec.ts",
  tsconfig: "./tsconfig.json",
  forbidOnly: !!process.env.CI,
  reporter: "line",
  use: { baseURL, browserName: "chromium" },
  webServer: {
    command: `npm run ${server} -- --hostname 127.0.0.1 --port 3100`,
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    timeout: 90_000,
  },
});

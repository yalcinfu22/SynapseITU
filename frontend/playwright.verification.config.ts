import { defineConfig } from "@playwright/test";

// Auth local-development mode intentionally accepts exactly localhost:3000/8000.
export default defineConfig({
  testDir: "../tests/frontend/e2e",
  testMatch: "**/manual-verification.live.spec.ts",
  tsconfig: "./tsconfig.json",
  forbidOnly: !!process.env.CI,
  reporter: "line",
  timeout: 180_000,
  use: { baseURL: "http://localhost:3000", browserName: "chromium" },
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3000",
    url: "http://localhost:3000/api/health",
    reuseExistingServer: false,
    timeout: 90_000,
    env: {
      NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT: "true",
      NEXT_PUBLIC_AUTH_LOCAL_DEMO: "false",
      NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000",
    },
  },
});

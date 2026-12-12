import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const backendUrl = "http://127.0.0.1:18100";
const frontendUrl = "http://127.0.0.1:15173";
const artifacts = fileURLToPath(new URL("../../artifacts/browser", import.meta.url));
const shutdown = { signal: "SIGTERM" as const, timeout: 5000 };

export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  forbidOnly: !!process.env.CI,
  outputDir: artifacts,
  use: {
    baseURL: frontendUrl,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: [
    {
      name: "API",
      command: "exec uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 18100",
      cwd: fileURLToPath(new URL("../../backend", import.meta.url)),
      url: `${backendUrl}/api/health`,
      timeout: 30_000,
      reuseExistingServer: false,
      gracefulShutdown: shutdown,
    },
    {
      name: "Web",
      command: "exec npm run dev -- --port 15173",
      cwd: fileURLToPath(new URL("../../frontend", import.meta.url)),
      env: { VITE_API_PROXY: backendUrl },
      url: frontendUrl,
      timeout: 30_000,
      reuseExistingServer: false,
      gracefulShutdown: shutdown,
    },
  ],
});

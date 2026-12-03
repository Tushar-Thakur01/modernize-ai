import { defineConfig, devices } from "@playwright/test";

const windows = process.platform === "win32";
const python = windows ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
const npm = windows ? "npm.cmd" : "npm";
export default defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  workers: 1,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:3000",
    channel:
      process.env.MODERNIZE_BROWSER_CHANNEL || (windows ? "chrome" : undefined),
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command:
        python +
        " -m uvicorn backend.modernize.main:app --host 127.0.0.1 --port 8000",
      cwd: "..",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: true,
    },
    {
      command: npm + " run dev",
      url: "http://127.0.0.1:3000",
      reuseExistingServer: true,
    },
  ],
});

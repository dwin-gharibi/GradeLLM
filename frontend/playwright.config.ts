import { defineConfig, devices } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const chromium = findChromium();

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  workers: Number(process.env.PLAYWRIGHT_WORKERS ?? 2),
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    ...(process.env.GRADELLM_E2E_FIREFOX === "1"
      ? [{ name: "firefox", use: devices["Desktop Firefox"] }]
      : []),
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        launchOptions: chromium ? { executablePath: chromium } : {},
      },
    },
  ],
  webServer:
    process.env.CI || process.env.E2E_BASE_URL
      ? undefined
      : {
          command: "npx next start -H 127.0.0.1 -p 3000",
          url: "http://127.0.0.1:3000",
          reuseExistingServer: true,
          timeout: 60_000,
        },
});

function findChromium(): string | undefined {
  if (process.env.CHROMIUM_PATH) return process.env.CHROMIUM_PATH;

  const roots = [
    "/opt/pw-browsers",
    process.env.PLAYWRIGHT_BROWSERS_PATH,
  ].filter((value): value is string => Boolean(value));

  for (const root of roots) {
    if (!fs.existsSync(root)) continue;
    const candidates = fs
      .readdirSync(root)
      .filter(
        (entry) => entry.startsWith("chromium") && !entry.includes("headless"),
      )
      .sort()
      .reverse()
      .flatMap((entry) => [
        path.join(root, entry, "chrome-linux", "chrome"),
        path.join(root, entry),
      ]);
    for (const candidate of candidates) {
      if (fs.existsSync(candidate) && fs.statSync(candidate).isFile())
        return candidate;
    }
  }
  return undefined;
}

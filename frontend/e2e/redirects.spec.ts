import { expect, test } from "@playwright/test";

const KEY = process.env.GRADELLM_E2E_KEY ?? "";

test.skip(!KEY, "set GRADELLM_E2E_KEY to a service-account key to run these");

const OFFSITE = [
  "https://evil.example/harvest",
  "//evil.example/harvest",
  "/\\evil.example",
];

test.describe("where signing in can send you", () => {
  for (const next of OFFSITE) {
    test(`refuses to leave the site for ${next}`, async ({ page }) => {
      await page.goto(`/signin?next=${encodeURIComponent(next)}`);
      const origin = new URL(page.url()).origin;

      await page.getByRole("tab", { name: "API key" }).click();
      await page.getByLabel("Service-account key").fill(KEY);
      await page.getByRole("button", { name: "Sign in", exact: true }).click();

      await page.waitForURL((url) => !url.pathname.startsWith("/signin"), {
        timeout: 15_000,
      });

      expect(new URL(page.url()).host).toBe(new URL(origin).host);
      expect(page.url()).not.toContain("evil.example");
    });
  }

  test("keeps an ordinary destination", async ({ page }) => {
    await page.goto(`/signin?next=${encodeURIComponent("/runs")}`);
    await page.getByRole("tab", { name: "API key" }).click();
    await page.getByLabel("Service-account key").fill(KEY);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();

    await page.waitForURL(/\/runs/, { timeout: 15_000 });
    expect(new URL(page.url()).pathname).toBe("/runs");
  });
});

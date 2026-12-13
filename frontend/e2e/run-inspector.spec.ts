import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const key = process.env.GRADELLM_E2E_KEY ?? "";
const run = process.env.GRADELLM_E2E_GRADED_RUN;
test.skip(!key, "Requires the seeded demo workspace");
test.beforeEach(async ({ page }) => {
  await page.addInitScript((token) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", "demo");
  }, key);
});

test("the dashboard, run list and settings fit a small phone", async ({
  page,
}) => {
  test.setTimeout(65000);
  await page.setViewportSize({ width: 320, height: 760 });
  for (const path of [
    "/",
    "/runs",
    "/settings",
    "/settings/configuration",
    "/settings/graders",
  ]) {
    await page.goto(path);
    await expect(page.locator("main h1")).toBeVisible({ timeout: 15000 });
    if (path === "/settings") {
      await expect(
        page.getByRole("checkbox", { name: /in the bell$/ }).first(),
      ).toBeVisible();
    }
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      path,
    ).toBeLessThanOrEqual(320);
  }
});

test("run execution permission alone does not enable release or hold", async ({
  page,
}) => {
  test.skip(!run, "A completed run is required");
  await page.route("**/api/v1/me/", async (route) => {
    const response = await route.fetch();
    const scopes = ["run.read", "run.execute"];
    await route.fulfill({
      response,
      json: { ...(await response.json()), permissions: scopes, scopes },
    });
  });
  await page.goto("/runs/" + run);
  await page.getByRole("button", { name: "Run actions" }).click();
  const release = page.getByRole("menuitem", { name: /Release the grade/ });
  const hold = page.getByRole("menuitem", { name: /Send back for review/ });
  await expect(release).toBeDisabled();
  await expect(release).toContainText("Your role cannot release grades");
  await expect(hold).toBeDisabled();
  await expect(hold).toContainText("Your role cannot hold grades");
});

test("staff can inspect the recorded judgments and open the evidence panels by keyboard", async ({
  page,
}) => {
  test.skip(!run, "A completed run with judgments is required");
  test.setTimeout(60000);
  await page.goto("/runs/" + run);
  const detail = page
    .getByText("Judge scores and reasoning", { exact: true })
    .first();
  await detail.press("Enter");
  await expect(detail.locator("..").getByRole("article").first()).toBeVisible({
    timeout: 12000,
  });
  await page.setViewportSize({ width: 375, height: 810 });
  for (const name of ["Tests", "Agents", "Desktop"]) {
    const button = page
      .getByRole("navigation", { name: "Run detail" })
      .getByRole("button", { name, exact: true });
    await button.press("Enter");
    await expect(button).toHaveAttribute("aria-current", "page");
    await expect(
      page
        .getByText(
          /Test results|No test results|Agent activity|Interactive sandbox/i,
        )
        .first(),
    ).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(375);
    const results = await new AxeBuilder({ page })
      .include("main")
      .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(results.violations.map((v) => v.id)).toEqual([]);
  }
});

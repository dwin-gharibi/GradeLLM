import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
const key = process.env.GRADELLM_E2E_KEY;
const run = process.env.GRADELLM_E2E_GRADED_RUN;
test.skip(!key, "Requires a seeded workspace");
test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ({ token, org }) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", org);
    },
    { token: key!, org: process.env.GRADELLM_E2E_TENANT || "demo" },
  );
});

test("dashboard preferences and pinned tools persist independently", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Customize", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "Customize dashboard" });
  await modal.getByLabel("Show illustrated shortcuts").uncheck();
  await modal.getByRole("checkbox", { name: "Workspace totals" }).uncheck();
  await modal
    .getByRole("button", { name: "Move Score distribution up" })
    .click();
  await modal.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Pin Dashboard" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(
    page.getByRole("group", { name: "Workspace shortcuts" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Workspace totals" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Pin Dashboard" }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Customize", exact: true }).click();
  await modal.getByRole("button", { name: "Reset layout" }).click();
  await modal.getByRole("button", { name: "Done" }).click();
  const scene = page.getByRole("group", { name: "Workspace shortcuts" });
  await expect(scene.getByRole("link")).toHaveCount(7);
  await scene.getByRole("link", { name: "Edit rubrics" }).press("Enter");
  await expect(
    page.getByRole("heading", { name: "Rubrics", exact: true }),
  ).toBeVisible();
});

test("the inspector changes criterion, opens judgments and preserves compact controls", async ({
  page,
}) => {
  test.skip(!run, "Needs a run with recorded judgments");
  await page.goto("/runs/" + run);
  const picker = page.getByRole("group", { name: "Choose a criterion" });
  const last = picker.getByRole("button").last();
  await last.click();
  await expect(last).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("link", { name: /Inspect calculation/ }).click();
  await expect(page).toHaveURL(/#points-/);
  const nav = page.getByRole("navigation", { name: "Run detail" });
  await nav.getByRole("button", { name: "Judge arena" }).click();
  const judge = page
    .getByRole("group", { name: "Judge scores" })
    .getByRole("button")
    .first();
  await judge.press("Enter");
  await expect(judge).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("article").first()).toBeVisible();
  await page.getByRole("button", { name: "Compact view", exact: true }).click();
  await expect(nav.locator("svg")).toHaveCount(0);
  await nav.getByRole("button", { name: "Feedback" }).click();
  await expect(page.getByRole("heading", { name: "Summary" })).toBeVisible();
});

test("search scopes evidence without fetching individual timelines", async ({
  page,
}) => {
  const requests: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/api/v1/")) requests.push(req.url());
  });
  await page.goto("/search");
  await page
    .getByRole("group", { name: "Search in" })
    .getByRole("button", { name: "Evidence" })
    .click();
  const response = page.waitForResponse((r) =>
    r.url().includes("/runs/evidence-keys/"),
  );
  await page.getByLabel("Search everything").fill("test");
  expect((await response).status()).toEqual(200);
  expect(requests.filter((url) => url.includes("/timeline/"))).toEqual([]);
});

test("sidebar can be folded for reading and restored", async ({ page }) => {
  await page.setViewportSize({ width: 1300, height: 670 });
  await page.goto("/submissions");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Expand sidebar" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Submissions" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(
    page.getByRole("button", { name: "Collapse sidebar" }),
  ).toBeVisible();
});

test("submission reader switches files and keeps raw detection separate", async ({
  page,
}) => {
  await page.goto("/submissions");
  await page.getByLabel("Filter submissions").fill("Ada Lovelace");
  await page
    .getByRole("button", { name: /Read submission from Ada Lovelace/ })
    .first()
    .click();
  await page.getByRole("button", { name: /^lru\.py/ }).click();
  await page.getByLabel("Find in file").fill("def ");
  await expect(
    page.getByRole("button", { name: "Next matching line" }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Next matching line" }).click();
  await expect(page.getByText(/^2 of \d+$/)).toBeVisible();
  const scan = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(scan.violations.map((v) => [v.id, v.nodes[0].target])).toEqual([]);
  await page.setViewportSize({ width: 360, height: 740 });
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBeLessThanOrEqual(360);
  await page.getByRole("button", { name: /README\.md/ }).click();
  const preview = page.getByRole("region", {
    name: "File preview for README.md",
  });
  await expect(preview).toBeVisible();
  await expect(preview).not.toBeEmpty();
  await page.getByRole("button", { name: "Wrap lines" }).click();
  await page.getByRole("button", { name: "Details & evidence" }).click();
  await expect(page.getByText("SHA-256 checksum")).toBeVisible();
  await page.getByRole("button", { name: "Grading history" }).click();
  await expect(
    page.getByRole("table", { name: "Evaluation runs for this submission" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "All submissions" }).click();
  await expect(page.getByLabel("Filter submissions")).toHaveValue(
    "Ada Lovelace",
  );
});

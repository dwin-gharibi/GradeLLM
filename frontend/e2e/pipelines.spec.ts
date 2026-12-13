import { readFile } from "node:fs/promises";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
test.skip(!key, "Requires a demo service key.");

test.beforeEach(async ({ page }) => {
  await page.addInitScript((token) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", "demo");
  }, key);
  await page.goto("/pipelines");
  await page.getByRole("button", { name: "New pipeline" }).click();
});

test("build, version and grade a submission through the queued pipeline", async ({
  page,
  request,
}) => {
  test.setTimeout(90000);
  const headers = { Authorization: `Bearer ${key}`, "X-Tenant": "demo" };
  const assignments = await request.get("/api/v1/assignments/", { headers });
  expect(assignments.ok()).toBeTruthy();
  const assignment = (await assignments.json()).results[0].slug;
  const input = await request.post("/api/v1/submissions/", {
    headers,
    data: {
      assignment,
      auto_evaluate: false,
      files: [
        {
          path: "pipeline.md",
          content:
            "# Design\n\nUse a queue to limit the number of concurrent graders.\n",
        },
      ],
    },
  });
  expect(input.ok()).toBeTruthy();
  const id = (await input.json()).submission.id;

  const name = `Design review ${id.slice(0, 8)}`;
  await page.getByLabel("Pipeline name").fill(name);
  await page.getByRole("button", { name: /Maintainability/ }).click();
  await page.getByLabel("Points", { exact: true }).fill("25");
  await expect(page.getByText("90 pts", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save pipeline" }).click();
  await expect(page.getByText("Version 1 · Saved")).toBeVisible();
  const version1 = await page.getByLabel("Saved pipelines").inputValue();
  const first = await request.post("/api/v1/runs/", {
    headers,
    data: { submission: id, rubric: version1 },
  });
  expect(first.status()).toBe(202);
  const runId = (await first.json()).run.id;
  await expect
    .poll(
      async () => {
        const response = await request.get(`/api/v1/runs/${runId}/`, {
          headers,
        });
        return (await response.json()).status;
      },
      { timeout: 30000 },
    )
    .toMatch(/^(completed|needs_review)$/);
  await page.getByRole("button", { name: "Move stage 2 up" }).click();
  await expect(page.getByLabel("Stage name")).toHaveValue("Final review");
  await expect(
    page.getByRole("button", { name: "Run pipeline" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Save new version" }).click();
  await expect(page.getByText("Version 2 · Saved")).toBeVisible();
  await page.reload();
  await page
    .getByLabel("Saved pipelines")
    .selectOption({ label: `${name} · v2` });
  await expect(page.getByLabel("Grader name")).toHaveValue("Documentation");
  await page.getByLabel("Submission", { exact: true }).selectOption(id);
  await page.getByRole("button", { name: "Run pipeline" }).click();
  const runner = page.getByRole("region", { name: "Run pipeline" });
  await expect(runner.locator("strong")).toHaveText(/\/ 90$/, {
    timeout: 45000,
  });
  await expect(runner.getByText("Maintainability")).toBeVisible();
  const compare = page.getByRole("button", { name: "Compare versions" });
  await compare.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("1 / 1", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("link", { name: /View run for/ })).toHaveCount(
    2,
  );
  await expect(dialog.locator(`a[href="/runs/${runId}"]`)).toBeVisible();
  await dialog.getByText("Compare with instructor scores").click();
  const mark = dialog.getByLabel("Instructor score for " + id);
  await mark.fill("101");
  await expect(
    dialog.getByRole("button", { name: "Export report" }),
  ).toBeDisabled();
  await mark.fill("0");
  await expect(dialog.getByText(/1 of 1 pairs scored/)).toBeVisible();
  await expect(
    dialog.getByRole("table", { name: "Accuracy against instructor scores" }),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "Save references" }).click();
  const path = await (await download).path();
  await mark.fill("93");
  await dialog.getByLabel("Load references").setInputFiles(path);
  await expect(dialog.getByRole("alert")).toContainText("conflicts");
  await expect(mark).toHaveValue("93");
  await dialog.getByRole("button", { name: "Clear marks" }).click();
  await expect(dialog.getByText(/Partial coverage/)).toBeVisible();
  await dialog.getByLabel("Load references").setInputFiles(path);
  await expect(mark).toHaveValue("0");
  const report = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "Export report" }).click();
  const result = JSON.parse(
    await readFile(await (await report).path(), "utf8"),
  );
  expect(result.results.count).toBe(1);
  expect(result.results.rows[0].submission).toBe(id);
  expect(result.results.baseline.meanAbsoluteError).toBeCloseTo(
    result.comparison.pairs[0].baseline.percentage,
  );
  const { violations } = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(compare).toBeFocused();
  await runner.getByRole("link", { name: /View run/ }).click();
  await expect(page).toHaveURL(/\/runs\/[a-f0-9-]+$/);
});

test("narrow screens support keyboard editing, validation and discard", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page
    .getByRole("button", { name: "Add grader to stage 2" })
    .press("Enter");
  await expect(
    page.getByRole("region", { name: "Grader settings" }),
  ).toBeFocused();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "needs grading instructions",
  );
  const save = page.getByRole("button", { name: "Save pipeline" });
  await expect(save).toBeDisabled();
  await page.getByLabel("Grading instructions").fill("Review the tests.");
  await expect(save).toBeEnabled();
  await page.getByRole("button", { name: "Back to flow" }).click();
  await expect(page.getByRole("button", { name: /Grader 4/ })).toBeFocused();
  await page.getByRole("button", { name: "New pipeline" }).click();
  await page.getByRole("button", { name: "Discard changes" }).click();
  await expect(page.getByText("100 pts", { exact: true })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
});

import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(!key, "Requires the seeded grading workspace");

test("a rejected launch keeps the upload and stops on an edited question", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.GRADELLM_E2E_ADMISSION_CLOSED !== "1",
    "Use a disposable workspace with max_concurrent_runs set to zero and the panel disabled.",
  );
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  const title = "Length " + Date.now().toString(36);
  const writes: string[] = [];
  const reviewedAttempts: number[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/api/v1/runs/"))
      reviewedAttempts.push(req.postDataJSON().reviewed_attempt);
    if (
      req.method() === "POST" &&
      /\/api\/v1\/(submissions|runs)\/$/.test(req.url())
    )
      writes.push(new URL(req.url()).pathname);
  });
  await page.goto("/grade");
  await page.getByLabel("Question title").fill(title);
  await page
    .getByLabel("Question and instructions")
    .fill("Report the length in metres.");
  await page.getByLabel("Scoring rubric").selectOption("new");
  await page
    .getByLabel("What earns full credit?")
    .fill("Give the length and the unit.");
  await page.getByLabel("Include test results in the score").check();
  const created = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      r.url().endsWith("/api/v1/assignments/"),
  );
  await page.getByRole("button", { name: "Save and continue" }).click();
  const assignment = await (await created).json();
  const suite = await request.post("/api/v1/test-suites/", {
    headers,
    data: {
      assignment: assignment.id,
      slug: "length-" + assignment.id,
      title: "Unit check",
      criterion_key: "correctness",
      cases: [
        { key: "units", command: "grep -q ' m' solution.txt", points: 1 },
      ],
    },
  });
  expect(suite.status()).toBe(201);
  await page.getByLabel("Learner name").fill("Example learner");
  await page.getByLabel("Solution text").fill("12 m");
  await page.getByRole("button", { name: "Choose judges and tests" }).click();
  const posted = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      r.url().endsWith("/api/v1/submissions/"),
  );
  await page.getByRole("button", { name: "Start grading" }).click();
  const { submission } = await (await posted).json();
  await expect(page.getByText(/runs in flight/)).toBeVisible();
  expect(reviewedAttempts).toEqual([submission.attempt]);
  const edit = await request.patch(
    "/api/v1/assignments/" + assignment.id + "/",
    {
      headers,
      data: { instructions: "Report the length in centimetres." },
    },
  );
  expect(edit.ok()).toBe(true);
  await page.getByRole("button", { name: "Retry grading" }).click();
  const review = page.getByRole("link", {
    name: "Review updated question and rubric",
  });
  await expect(review).toHaveAttribute(
    "href",
    "/grade?submission=" + submission.id,
  );
  expect(writes).toEqual(["/api/v1/submissions/", "/api/v1/runs/"]);
  await review.click();
  await expect(
    page.getByText("Report the length in centimetres.").first(),
  ).toBeVisible();
});

test("an instructor saves a question, grades a solution and inspects test evidence", async ({
  page,
}) => {
  test.setTimeout(240_000);
  const code = "sum-" + Date.now().toString(36);
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  await page.goto("/grade");
  await page.getByLabel("Question title").fill(code);
  await page
    .getByLabel("Question and instructions")
    .fill("Write a Python function add(a, b) that returns the sum.");
  await page.getByLabel("Scoring rubric").selectOption("new");
  await page
    .getByLabel("What earns full credit?")
    .fill("Return a + b for positive and negative integers.");
  await page.getByLabel("Include test results in the score").check();
  await expect(page.getByRole("slider", { name: "Test weight" })).toHaveValue(
    "40",
  );
  await page.getByRole("button", { name: "Save and continue" }).click();

  await page.getByLabel("Learner name").fill("Example learner");
  await page
    .getByLabel("Solution text")
    .fill("def add(a, b):\n    return a + b\n");
  await page.getByLabel("Solution file name").fill("solution.py");
  await page.getByRole("button", { name: "Choose judges and tests" }).click();

  async function selectOnlyHeuristic() {
    const panel = page.locator("fieldset > section").filter({
      has: page.getByRole("heading", { name: "Judge panel", exact: true }),
    });
    const heuristic = panel
      .locator("label")
      .filter({ has: page.getByText("heuristic", { exact: true }) })
      .getByRole("checkbox");
    await expect(heuristic).toBeVisible();
    for (const box of await panel.getByRole("checkbox").all()) {
      if (await box.isChecked()) await box.uncheck();
    }
    await heuristic.check();
    await expect(panel.getByRole("checkbox", { checked: true })).toHaveCount(1);
  }
  await selectOnlyHeuristic();
  await page.getByRole("button", { name: "Add test suite" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill(code);
  await dialog.getByLabel("Identifier").fill(code);
  await dialog.getByRole("button", { name: "Add a case" }).click();
  await dialog.getByLabel("Key").fill("negative");
  await dialog.getByLabel("What it checks").fill("Adds negative integers");
  await dialog
    .getByLabel("Command")
    .fill("python -c 'from solution import add; assert add(-1, -2) == -3'");
  await dialog.getByRole("button", { name: "Define", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(
    page.getByRole("checkbox", { name: new RegExp(code) }),
  ).toBeChecked();

  const accepted = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/runs/"),
  );
  await page.getByRole("button", { name: "Start grading" }).click();
  const response = await accepted;
  expect(response.status()).toBe(202);
  const { run } = await response.json();
  expect(run.options.judges).toEqual(["heuristic"]);
  expect(run.options.test_suite_ids).toHaveLength(1);
  await expect(page).toHaveURL(new RegExp("/runs/" + run.id), {
    timeout: 30_000,
  });
  await expect(page.getByText("Score", { exact: true }).first()).toBeVisible({
    timeout: 180_000,
  });
  await page
    .getByRole("navigation", { name: "Run detail" })
    .getByRole("button", { name: "Tests" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Test results" }),
  ).toBeVisible();
  await expect(
    page.getByText("Instructor tests", { exact: false }).first(),
  ).toBeVisible();
  await expect(page.getByText(/1 passed · 0 failed/).first()).toBeVisible();

  await page.goto("/grade");
  const source = page.getByLabel("Question source");
  const option = source.getByRole("option", {
    name: new RegExp("^" + code + " ·"),
  });
  await source.selectOption((await option.getAttribute("value"))!);
  await page.getByRole("button", { name: "Continue to solution" }).click();
  await page.getByLabel("Learner name").fill("Another learner");
  await page
    .getByLabel("Solution text")
    .fill("def add(a, b): return abs(a + b)");
  await page.getByLabel("Solution file name").fill("solution.py");
  await page.getByRole("button", { name: "Choose judges and tests" }).click();
  await expect(
    page.getByRole("checkbox", { name: new RegExp(code) }),
  ).toBeChecked();
  await selectOnlyHeuristic();
  const submitted = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/runs/"),
  );
  await page.getByRole("button", { name: "Start grading" }).click();
  const secondResponse = await submitted;
  expect(secondResponse.status()).toBe(202);
  const { run: other } = await secondResponse.json();
  expect(other.id).not.toBe(run.id);
  expect(other.options.judges).toEqual(["heuristic"]);
  expect(other.rubric).toEqual(run.rubric);
  expect(other.options.test_suite_ids).toEqual(run.options.test_suite_ids);
  await expect(page).toHaveURL(new RegExp("/runs/" + other.id), {
    timeout: 30_000,
  });
  await expect(page.getByText("Score", { exact: true }).first()).toBeVisible({
    timeout: 180_000,
  });
  await page
    .getByRole("navigation", { name: "Run detail" })
    .getByRole("button", { name: "Tests" })
    .click();
  await expect(page.getByText(/0 passed · 1 failed/).first()).toBeVisible();
  await page.goto("/compare?left=" + run.id + "&right=" + other.id);
  await expect(page.getByLabel("Baseline run A")).toHaveValue(run.id);
  await expect(page.getByLabel("Comparison run B")).toHaveValue(other.id);
  await page
    .locator("summary")
    .filter({ hasText: "Correctness" })
    .first()
    .click();
  await expect(page.getByText("Evidence by source")).toBeVisible();
});

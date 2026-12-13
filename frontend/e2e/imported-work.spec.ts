import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(!key, "Requires the seeded grading workspace");

test("grade an imported attempt with its assignment rubric without uploading it again, then release it manually", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const slug = "imported-" + Date.now().toString(36);
  const headers = { Authorization: `Bearer ${key}`, "X-Tenant": tenant };
  const scale = await request.post("/api/v1/rubrics/", {
    headers,
    data: {
      title: `Explanation ${slug}`,
      slug,
      total_points: 10,
      review_confidence_threshold: 0,
      criteria: [
        {
          key: "clarity",
          title: "Clarity",
          description:
            "Explain how a queue controls the number of jobs in progress.",
          judge_prompt: "Award credit for describing bounded concurrency.",
          weight: 10,
          modality_weights: { judge: 1 },
        },
      ],
    },
  });
  expect(scale.ok()).toBeTruthy();
  const rubric = await scale.json();
  const question = await request.post("/api/v1/assignments/", {
    headers,
    data: {
      title: `Queues ${slug}`,
      slug,
      instructions:
        "Explain how a fixed number of workers can handle a burst of jobs.",
      default_rubric: rubric.id,
    },
  });
  expect(question.ok()).toBeTruthy();
  const assignment = await question.json();
  const policy = await request.put(
    `/api/v1/configuration/config/assignments/${slug}/`,
    {
      headers,
      data: { config: { policy: { auto_release: false } } },
    },
  );
  expect(policy.ok()).toBeTruthy();
  const input = await request.post("/api/v1/submissions/", {
    headers,
    data: {
      assignment: slug,
      source: "api",
      external_ref: slug,
      auto_evaluate: false,
      learner_name: "Example learner",
      external_learner_id: slug,
      files: [
        {
          path: "answer.md",
          content:
            "A queue holds jobs until a worker is free. Four workers handle at most four jobs at once.",
        },
      ],
    },
  });
  expect(input.ok()).toBeTruthy();
  const { submission } = await input.json();

  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );

  const uploads: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/api/v1/submissions/"))
      uploads.push(req.url());
  });

  await page.goto(`/assignments/${assignment.id}`);
  await page.getByRole("link", { name: "Grade existing work" }).click();
  await expect(page.getByLabel("Scoring rubric")).toHaveValue(rubric.id);
  await page.getByRole("button", { name: "Continue to solution" }).click();
  await page.getByLabel("Ungraded only").check();
  await page.getByLabel("Find saved work").fill(slug);
  await page.getByRole("button", { name: new RegExp(slug) }).click();
  await expect(page.getByRole("list", { name: "Saved files" })).toContainText(
    "answer.md",
  );

  await page.goto(`/submissions?id=${submission.id}`);
  await page.getByRole("link", { name: "Set up grading" }).click();
  await expect(page.getByLabel("Question source")).toBeDisabled();
  await expect(page.getByLabel("Question source")).toHaveValue(assignment.id);
  await expect(page.getByLabel("Scoring rubric")).toHaveValue(rubric.id);
  await page.getByRole("button", { name: "Continue to solution" }).click();
  await expect(page.getByLabel("Upload solution files")).toHaveCount(0);
  await expect(page.getByRole("list", { name: "Saved files" })).toContainText(
    "answer.md",
  );
  await page.getByRole("button", { name: "Choose judges and tests" }).click();
  const offline = page.getByRole("checkbox", { name: /heuristic/i });
  await expect(offline).toBeVisible();
  for (const box of await page.locator('main input[type="checkbox"]').all()) {
    if ((await box.isChecked()) && (await box.isEnabled())) await box.uncheck();
  }
  await offline.check();

  const accepted = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith("/api/v1/runs/"),
  );
  await page.getByRole("button", { name: "Start grading" }).click();
  const response = await accepted;
  expect(response.status()).toBe(202);
  const { run } = await response.json();
  expect(run.submission).toBe(submission.id);
  expect(run.rubric).toBe(rubric.id);
  expect(run.options.judges).toEqual(["heuristic"]);
  await expect(page).toHaveURL(new RegExp("/runs/" + run.id));
  await expect(page.getByText("Score", { exact: true }).first()).toBeVisible({
    timeout: 180_000,
  });
  expect(uploads).toEqual([]);
  const attempts = await request.get(
    `/api/v1/submissions/?assignment=${assignment.id}`,
    { headers },
  );
  expect((await attempts.json()).count).toBe(1);

  const url = `/api/v1/runs/${run.id}/`;
  const finalRun = await (await request.get(url, { headers })).json();
  expect(finalRun).toMatchObject({
    status: "completed",
    grade: { needs_human_review: false, released_at: null },
  });
  const actions = page.getByRole("button", { name: "Run actions" });
  const release = page.getByRole("menuitem", { name: /Release the grade/ });
  await actions.click();
  await release.click();
  const dialog = page.getByRole("dialog", { name: "Release this grade" });
  await expect(dialog).not.toContainText("flagged for review");
  const reason = dialog.getByRole("textbox", { name: /ready to release/ });
  const confirm = dialog.getByRole("button", { name: "Release", exact: true });
  await reason.fill("   Checked   ");
  await expect(confirm).toBeDisabled();
  await reason.fill("  Verified  ");
  await expect(confirm).toBeEnabled();
  const published = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" && r.url().endsWith(url + "release/"),
  );
  await confirm.click();
  const result = await published;
  expect(result.request().postDataJSON()).toEqual({ reason: "Verified" });
  expect(result.status()).toBe(200);
  expect((await result.json()).grade.released_at).toBeTruthy();
  await expect(dialog).toBeHidden();
  await page.reload();
  await actions.click();
  await expect(release).toBeDisabled();
  await expect(release).toContainText("already released");
  await expect(
    page.getByRole("menuitem", { name: /Send back for review/ }),
  ).toBeEnabled();
});

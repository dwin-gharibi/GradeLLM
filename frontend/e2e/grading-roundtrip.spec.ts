import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test.skip(
  process.env.GRADELLM_PREVIEW_ROUNDTRIP !== "1",
  "Opt in on a private preview with a working Docker runner.",
);
test("import two Python submissions, run instructor tests and a judge, compare and export", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const tenant = process.env.GRADELLM_E2E_TENANT || "demo";
  const slug = "signed-change-" + randomUUID().slice(0, 8);
  await page.goto("/signin");
  await page
    .getByLabel("Username", { exact: true })
    .fill(process.env.GRADELLM_PREVIEW_USER || "preview");
  await page
    .locator('input[type="password"]')
    .first()
    .fill(process.env.GRADELLM_PREVIEW_PASSWORD || "");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const overview = page.getByRole("heading", { name: "Overview", exact: true });
  const picker = page.getByRole("heading", {
    name: "Choose an organisation",
    exact: true,
  });
  await expect(overview.or(picker)).toBeVisible({ timeout: 45000 });
  if (await picker.isVisible()) {
    await page
      .getByRole("button")
      .filter({ has: page.getByText(tenant, { exact: true }) })
      .click();
    await expect(overview).toBeVisible({ timeout: 45000 });
  }
  expect(
    await page.evaluate(() => localStorage.getItem("gradellm.tenant")),
  ).toBe(tenant);
  const token = await page.evaluate(() =>
    localStorage.getItem("gradellm.token"),
  );
  expect(!!token).toBe(true);
  const headers = { Authorization: "Bearer " + token, "X-Tenant": tenant };
  const root = "/api/v1/";
  async function post(path: string, data: object) {
    const res = await request.post(root + path, { headers, data });
    if (!res.ok())
      throw Error(
        path + " HTTP " + res.status() + " " + (await res.text()).slice(0, 320),
      );
    return res.json();
  }
  async function transfer(dataset: string, rows: object[]) {
    const data = { format: "json", content: JSON.stringify(rows) };
    const url = "exports/transfer/" + dataset + "/";
    const checked = await post(url, { ...data, apply: false });
    expect(checked).toMatchObject({
      valid: true,
      count: rows.length,
      applied: 0,
    });
    const stored = await post(url, { ...data, apply: true });
    expect(stored.applied).toBe(rows.length);
    return stored.rows;
  }
  async function evidence(runId: string, group: "judgments" | "tests") {
    const res = await request.get(root + "runs/" + runId + "/evidence/", {
      headers,
      params: { group, page_size: 200 },
    });
    expect(res.status()).toBe(200);
    return (await res.json()).results;
  }
  const rubric = await post("rubrics/", {
    slug,
    title: "Signed change · tests and explanation",
    total_points: 10,
    review_confidence_threshold: 0,
    criteria: [
      {
        key: "correctness",
        title: "Correctness",
        weight: 10,
        description:
          "Preserve the sign of the change for both warming and cooling.",
        judge_prompt:
          "Check that the solution subtracts the start temperature from the end and explains negative values.",
        modality_weights: { execution: 0.8, judge: 0.2 },
      },
    ],
  });
  const [assignment] = await transfer("assignments", [
    {
      slug,
      title: "Temperature change in Python",
      default_rubric: rubric.id,
      instructions:
        "Define change(start, end) in solution.py. Return the signed difference in degrees. Include a short explanation.",
    },
  ]);
  const names = ["Mira Chen", "Alex Reed"];
  const learners = names.map((display_name, i) => ({
    display_name,
    email: slug + "-" + i + "@example.org",
  }));
  await transfer("learners", learners);
  const submissions = await transfer(
    "submissions",
    learners.map(({ email }, i) => ({
      learner_email: email,
      assignment: slug,
      external_ref: slug + "-" + i,
      files: [
        {
          path: "solution.py",
          text:
            "def change(start, end):\n    return " +
            (i ? "abs(end - start)" : "end - start") +
            "\n",
        },
        {
          path: "README.md",
          text: i
            ? "The magnitude is always positive."
            : "Subtract the starting temperature from the ending temperature. A negative value means cooling.",
        },
      ],
    })),
  );
  const suite = await post("test-suites/", {
    slug,
    assignment: assignment.id,
    title: "Warming and cooling",
    criterion_key: "correctness",
    cases: [
      {
        key: "warming",
        title: "Warming by five degrees",
        command:
          "python -c 'from solution import change; assert change(2,7)==5'",
      },
      {
        key: "cooling",
        title: "Cooling by five degrees",
        command:
          "python -c 'from solution import change; assert change(7,2)==-5'",
      },
    ],
  });
  console.log("Imported", slug, assignment.id, suite.id);
  const runs = [];
  for (const [index, submission] of submissions.entries()) {
    const { run } = await post("runs/", {
      submission: submission.id,
      rubric: rubric.id,
      grading_request_id: randomUUID(),
      options: { judges: ["heuristic"], test_suite_ids: [suite.id] },
    });
    console.log("Grading", run.id);
    await page.goto("/runs/" + run.id);
    await expect(page.getByText("Score", { exact: true }).first()).toBeVisible({
      timeout: 90000,
    });
    await page
      .getByRole("navigation", { name: "Run detail" })
      .getByRole("button", { name: "Tests" })
      .click();
    await expect(
      page
        .getByText(index ? /1 passed · 1 failed/ : /2 passed · 0 failed/)
        .first(),
    ).toBeVisible({ timeout: 15000 });
    const stored = await (
      await request.get(root + "runs/" + run.id + "/", { headers })
    ).json();
    expect(stored.grade.max_points).toBe(10);
    expect(stored.options.judges).toEqual(["heuristic"]);
    expect(await evidence(run.id, "judgments")).toContainEqual(
      expect.objectContaining({
        kind: "judgment",
        key: "judge.correctness",
        judge: "heuristic-v1",
        normalized_value: expect.any(Number),
      }),
    );
    expect(await evidence(run.id, "tests")).toContainEqual(
      expect.objectContaining({
        kind: "metric",
        key: "tests.defined.pass_ratio." + slug,
        normalized_value: index ? 0.5 : 1,
      }),
    );
    runs.push(stored);
  }
  expect(runs[0].grade.total_points).toBeGreaterThan(
    runs[1].grade.total_points,
  );
  await page.goto("/compare?left=" + runs[1].id + "&right=" + runs[0].id);
  await expect(page.getByLabel("Baseline run A")).toHaveValue(runs[1].id);
  await expect(page.getByLabel("Comparison run B")).toHaveValue(runs[0].id);
  const scores = page.locator("#scores");
  await scores.locator("summary").filter({ hasText: "Correctness" }).click();
  await expect(
    scores.getByRole("heading", { name: "Evidence by source" }),
  ).toBeVisible();
  for (const dataset of ["submissions", "grades", "reports"]) {
    for (const format of ["json", "csv", "pdf"]) {
      const res = await request.get(
        root +
          "exports/transfer/" +
          dataset +
          "/" +
          format +
          "/?assignment=" +
          slug,
        { headers },
      );
      expect(res.status()).toBe(200);
      const content = await res.body();
      if (format === "pdf") {
        expect(content.subarray(0, 5).toString()).toBe("%PDF-");
        expect(content.length).toBeGreaterThan(800);
        continue;
      }
      for (const l of learners) expect(content.toString()).toContain(l.email);
      if (format === "json") {
        const rows = JSON.parse(content.toString());
        expect(rows).toHaveLength(2);
        if (dataset === "reports")
          for (const run of runs)
            expect(rows).toContainEqual(
              expect.objectContaining({
                run_id: run.id,
                total_points: run.grade.total_points,
                max_points: 10,
              }),
            );
      }
    }
  }
  console.log(
    "Results verified",
    runs.map((r) => [r.id, r.grade.total_points]),
  );
});

import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const token = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const judge = "or-ling-free";
const model = "meta/muse-ember-1.1:free";

test.skip(
  !token || process.env.GRADELLM_LIVE_TESTS !== "1",
  "Requires explicit live opt-in and a disposable OpenRouter-enabled workspace",
);
test.use({ trace: "off" });

test.beforeEach(async ({ page }) => {
  test.setTimeout(240_000);
  await page.addInitScript(
    ([key, workspace]) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [token, tenant],
  );
  const catalogue = await page.request.get("/api/v1/judges/", {
    headers: { Authorization: "Bearer " + token, "X-Tenant": tenant },
  });
  expect(catalogue.ok()).toBe(true);
  const config = await catalogue.json();
  expect(config.default_judges).toEqual([judge]);
  expect(config.judges).toContainEqual(
    expect.objectContaining({ name: judge, available: true, model }),
  );
});

test("online verdicts bypass saved answers and disappear after edits", async ({
  page,
}) => {
  await page.goto("/judges");
  await page.getByRole("button", { name: "Online models" }).click();
  const search = page.getByPlaceholder("Judge, model or provider");
  await search.fill(judge);
  await page.getByRole("link", { name: "Try " + judge, exact: true }).click();
  const question = page.getByLabel("Criterion", { exact: true });
  await question.fill(
    "Award 10 points if both metres and seconds appear. Otherwise award 0.",
  );
  const content = page.getByLabel("Content", { exact: true });
  await content.fill("The runner covered 100 metres in 14 seconds.");
  const panel = page.getByRole("list", { name: "Available judges" });
  await expect(panel.getByRole("checkbox", { checked: true })).toHaveCount(1);
  await expect(
    panel.getByRole("checkbox", { name: /or-ling-free/ }),
  ).toBeChecked();
  await page.getByLabel("Request a fresh verdict").check();
  const summary = page.getByText(/One judge responded/);
  for (let i = 0; i < 2; i++) {
    const pending = page.waitForResponse(
      (res) =>
        res.url().endsWith("/api/v1/judge/") &&
        res.request().method() === "POST",
      { timeout: 120_000 },
    );
    await page.getByRole("button", { name: "Judge it", exact: true }).click();
    const result = await pending;
    expect(result.request().postDataJSON()).toMatchObject({
      judges: [judge],
      refresh: true,
    });
    expect(result.status()).toBe(200);
    const body = await result.json();
    expect(body.panel).toEqual({
      used: [judge],
      unavailable: [],
      failed: [],
      refused: [],
    });
    expect(body.verdicts).toHaveLength(1);
    expect(body.verdicts[0]).toMatchObject({
      judge: model,
      from_cache: false,
      score: 10,
    });
    expect(body.verdicts[0].tokens_used).toBeGreaterThan(0);
    await expect(summary).toBeVisible();
  }
  await content.fill("The runner covered 100 metres.");
  await expect(summary).toHaveCount(0);
});

test("grade a saved solution online and verify the arena, PDF and exported evidence", async ({
  page,
}, info) => {
  await page.goto("/grade");
  const id = randomUUID().slice(0, 8);
  await page.getByLabel("Question title").fill("Distance and time " + id);
  await page
    .getByLabel("Question and instructions")
    .fill("Report distance in metres and time in seconds.");
  await page.getByLabel("Scoring rubric").selectOption("new");
  await page
    .getByLabel("What earns full credit?")
    .fill("Give half credit for each measurement with a correct unit.");
  const weight = page.getByRole("checkbox", {
    name: "Include test results in the score",
  });
  await expect(weight).not.toBeChecked();
  await weight.check();
  await expect(page.getByLabel("Test weight")).toHaveValue("40");
  await page.getByLabel("Test weight").press("ArrowRight");
  await expect(page.getByText("Judges 59%")).toBeVisible();
  await weight.uncheck();
  await page.getByRole("button", { name: "Save and continue" }).click();
  await page.getByLabel("Learner name").fill("Practice learner " + id);
  await page
    .getByLabel("Solution text")
    .fill("Observation " + id + ". The train moved 250 metres in 15 seconds.");
  await page.getByLabel("Solution file name").fill("answer.txt");
  await page.getByRole("button", { name: "Choose judges and tests" }).click();
  const list = page.getByRole("list", { name: "Available judges" });
  await expect(list.getByRole("checkbox", { checked: true })).toHaveCount(1);
  await expect(
    list.getByRole("checkbox", { name: /or-ling-free/ }),
  ).toBeChecked();
  const creating = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/api/v1/runs/"),
    { timeout: 120_000 },
  );
  await page.getByRole("button", { name: "Start grading" }).click();
  const result = await creating;
  expect(result.status()).toBe(202);
  const { run } = await result.json();
  expect(run.options.judges).toEqual([judge]);
  await expect(page).toHaveURL(new RegExp("/runs/" + run.id), {
    timeout: 30_000,
  });
  await expect(page.getByText("Score", { exact: true }).first()).toBeVisible({
    timeout: 120_000,
  });
  await page
    .getByRole("navigation", { name: "Run detail" })
    .getByRole("button", { name: "Judge arena" })
    .click();
  await expect(page.getByText(model, { exact: false }).first()).toBeVisible();
  const headers = { Authorization: "Bearer " + token, "X-Tenant": tenant };
  const detail = "/api/v1/runs/" + run.id + "/";
  const original = await (await page.request.get(detail, { headers })).json();
  expect(original.grade.max_points).toBe(10);
  expect(original.grade.review_reasons.join(" ")).not.toMatch(
    /execution|test suite/i,
  );
  expect(original.criterion_scores[0].breakdown.modalities).toMatchObject([
    { modality: "judge", weight: 1 },
  ]);
  const url = "/api/v1/exports/runs/" + run.id + "/";
  const evidence = await page.request.get(url + "evidence.json/", { headers });
  expect(evidence.ok()).toBe(true);
  const { rows } = await evidence.json();
  const judgments = rows.filter(
    (row: { kind: string }) => row.kind === "judgment",
  );
  expect(judgments).toHaveLength(1);
  expect(judgments[0]).toMatchObject({ judge: model, cache_hit: false });
  expect(judgments[0].tokens_used).toBeGreaterThan(0);
  const pdf = await page.request.get(url + "run.pdf/", { headers });
  expect(pdf.status()).toBe(200);
  const bytes = await pdf.body();
  expect(bytes.subarray(0, 5).toString()).toBe("%PDF-");
  await info.attach("run.pdf", { body: bytes, contentType: "application/pdf" });
  await info.attach("evidence.json", {
    body: await evidence.body(),
    contentType: "application/json",
  });

  if (process.env.GRADELLM_E2E_REVIEW === "1") {
    const released = await page.request.post(detail + "release/", {
      headers,
      data: {
        reason: "Verified both measurements in the practice submission.",
      },
    });
    expect(released.status()).toBe(200);
    await page.reload();
    await page
      .getByRole("navigation", { name: "Run detail" })
      .getByRole("button", { name: "Breakdown" })
      .click();
    await page.getByRole("button", { name: "Override", exact: true }).click();
    await expect(page.getByText(/withdraws the released report/)).toBeVisible();
    const input = page.getByRole("spinbutton");
    const save = page.getByRole("button", { name: "Save", exact: true });
    await input.fill("");
    await page
      .getByPlaceholder("Why are you changing this?")
      .fill("Practice correction for report verification.");
    await expect(save).toBeDisabled();
    const points = original.grade.total_points === 8 ? 9 : 8;
    await input.fill(String(points));
    const response = page.waitForResponse((r) =>
      r.url().endsWith(detail + "override/"),
    );
    await save.click();
    expect((await response).status()).toBe(200);
    const revised = await (await page.request.get(detail, { headers })).json();
    const report = await (
      await page.request.get(detail + "report/", { headers })
    ).json();
    expect(revised.grade).toMatchObject({
      total_points: points,
      released_at: null,
      needs_human_review: true,
    });
    expect(report.released_at).toBeNull();
    expect(report.body.grade.points).toBe(points);
    expect(report.body.criteria[0].points).toBe(points);
    await expect(
      page.getByText(/Score edited after release/).first(),
    ).toBeVisible();
  }
});

test("import a class, grade both submissions online and reconcile all exports", async ({
  request,
}) => {
  const prefix = randomUUID().slice(0, 8);
  const headers = { Authorization: "Bearer " + token, "X-Tenant": tenant };
  const api = "/api/v1/";
  const transfer = api + "exports/transfer/";
  const slug = "motion-" + prefix;
  const emails = [0, 1].map((i) => "lab-" + prefix + "-" + i + "@example.org");
  const standard =
    "Award 5 points for explicitly giving a distance in metres and 5 points for explicitly giving a time in seconds. Missing units earn no credit. Only these two checks count.";
  const rubric = await request.post(api + "rubrics/", {
    headers,
    data: {
      title: "Measurements " + prefix,
      slug,
      total_points: 10,
      criteria: [
        {
          key: "units",
          title: "Measurement units",
          weight: 10,
          description: standard,
          judge_prompt: standard,
          modality_weights: { judge: 1 },
        },
      ],
    },
  });
  expect(rubric.status()).toBe(201);
  const rubricId = (await rubric.json()).id;
  async function importRows(dataset: string, rows: object[]) {
    for (const apply of [false, true]) {
      const result = await request.post(transfer + dataset + "/", {
        headers,
        data: { format: "json", apply, content: JSON.stringify(rows) },
      });
      expect(result.status()).toBe(200);
      expect(await result.json()).toMatchObject({
        valid: true,
        count: rows.length,
        applied: apply ? rows.length : 0,
      });
    }
  }
  await importRows(
    "learners",
    emails.map((email, i) => ({
      display_name: "Lab " + prefix + " " + (i + 1),
      email,
    })),
  );
  await importRows("assignments", [
    {
      slug,
      title: "Motion lab " + prefix,
      default_rubric: rubricId,
      instructions:
        "Record your measured distance and elapsed time with their units.",
    },
  ]);
  const rows = emails.map((learner_email, i) => ({
    assignment: slug,
    learner_email,
    external_ref: slug + "-" + i,
    files: [
      {
        path: "observations.md",
        text:
          "# Motion lab " +
          prefix +
          "\n" +
          (i
            ? "Distance: 200 metres. Time: 15 (unit omitted)."
            : "Distance: 200 metres. Time: 15 seconds."),
      },
    ],
  }));
  await importRows("submissions", rows);
  const submissions = await request.get(api + "submissions/?page_size=100", {
    headers,
  });
  expect(submissions.ok()).toBe(true);
  const inventory = (await submissions.json()).results;
  const scores: number[] = [];
  const runIds: string[] = [];
  for (const row of rows) {
    const item = inventory.find(
      (s: { external_ref: string }) => s.external_ref === row.external_ref,
    );
    expect(item.learner.email).toBe(row.learner_email);
    const data = {
      submission: item.id,
      grading_request_id: randomUUID(),
      options: { judges: [judge], no_cache: true, cache_salt: randomUUID() },
    };
    const start = async () => {
      const result = await request.post(api + "runs/", {
        headers,
        data,
        timeout: 100_000,
      });
      expect(result.status()).toBe(202);
      return (await result.json()).run.id;
    };
    const run = await start();
    expect(await start()).toBe(run);
    runIds.push(run);
    await expect
      .poll(
        async () => {
          const current = await request.get(api + "runs/" + run + "/", {
            headers,
          });
          return (await current.json()).grade?.max_points;
        },
        { timeout: 100_000 },
      )
      .toBe(10);
    const snapshot = await request.get(
      api + "exports/runs/" + run + "/evidence.json/",
      { headers },
    );
    const judgments = (await snapshot.json()).rows.filter(
      (r: { kind: string }) => r.kind === "judgment",
    );
    expect(judgments).toHaveLength(1);
    expect(judgments[0]).toMatchObject({ judge: model, cache_hit: false });
    expect(judgments[0].tokens_used).toBeGreaterThan(0);
    const report = await request.get(api + "runs/" + run + "/report/", {
      headers,
    });
    scores.push((await report.json()).body.grade.points);
  }
  expect(scores).toEqual([10, 5]);
  for (const dataset of ["submissions", "grades", "reports"]) {
    for (const format of ["json", "csv", "pdf"]) {
      const result = await request.get(
        transfer + dataset + "/" + format + "/?assignment=" + slug,
        { headers },
      );
      expect(result.status()).toBe(200);
      if (format === "pdf") {
        expect((await result.body()).subarray(0, 5).toString()).toBe("%PDF-");
      } else if (format === "csv") {
        const csv = await result.text();
        for (const email of emails) expect(csv).toContain(email);
      } else {
        const exported = await result.json();
        expect(exported).toHaveLength(2);
        for (const [i, email] of emails.entries()) {
          const record = exported.find(
            (r: { learner_email: string }) => r.learner_email === email,
          );
          expect(record.assignment).toBe(slug);
          if (dataset === "submissions")
            expect(record.files).toEqual(rows[i].files);
          else {
            expect(record.run_id).toBe(runIds[i]);
            expect(
              record[dataset === "grades" ? "points" : "total_points"],
            ).toBe(scores[i]);
          }
        }
      }
    }
  }
});

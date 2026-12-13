import AxeBuilder from "@axe-core/playwright";
import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("a learner uploads a file and design notes, sees the receipt and the attempt limit", async ({
  page, request,
}) => {
  const teacher = process.env.GRADELLM_E2E_KEY;
  const student = process.env.GRADELLM_E2E_STUDENT_TOKEN;
  const tenant = process.env.GRADELLM_E2E_TENANT;
  test.skip(!teacher || !student || !tenant, "requires a disposable tenant, staff key and student token");
  const slug = `browser-${randomUUID().slice(0, 8)}`;
  const headers = { Authorization: `Bearer ${teacher}`, "X-Tenant": tenant! };
  expect((await request.post("/api/v1/assignments/", {
    headers, data: { slug, title: slug },
  })).status()).toBe(201);
  expect((await request.put(`/api/v1/configuration/config/assignments/${slug}/`, {
    headers, data: { config: { policy: { resubmission: { max_attempts: 1 } } } },
  })).ok()).toBeTruthy();

  await page.goto("/signin");
  await page.evaluate(([token, org]) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", org);
  }, [student!, tenant!]);
  await page.goto("/submissions");
  const add = page.getByRole("button", { name: "Add a submission" });
  await add.click();
  const assignment = page.getByLabel("Assignment", { exact: true }).filter({ has: page.getByRole("option", { name: slug, exact: true }) });
  const formAssignment = assignment.filter({ hasNot: page.getByRole("option", { name: "All assignments" }) });
  await formAssignment.selectOption(slug);
  await expect(page.getByLabel("Learner name")).toHaveCount(0);
  await expect(page.getByText("Grade it now")).toHaveCount(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map(({ id, nodes }) => ({ id, elements: nodes.map(node => node.target) }))).toEqual([]);

  await page.getByLabel("Upload files").setInputFiles({
    name: "queue.png", mimeType: "image/png",
    buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO9ZxK0AAAAASUVORK5CYII=", "base64"),
  });
  await page.getByLabel("Path of file 1").fill("notes/design.md");
  await page.getByLabel("Contents of file 1").fill("A replay keeps the first value.");
  const submitted = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/api/v1/submissions/"));
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  const response = await submitted;
  expect(response.status()).toBe(201);
  const submission = (await response.json()).submission;
  expect(submission.assets.map((asset: {path: string}) => asset.path).sort()).toEqual(["notes/design.md", "queue.png"]);
  await expect(page.getByRole("status").filter({hasText: "Attempt 1 includes 2 files"})).toBeVisible();

  await add.click();
  await formAssignment.selectOption(slug);
  await page.getByLabel("Path of file 1").fill("retry.md");
  await page.getByLabel("Contents of file 1").fill("A second attempt.");
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByText(/allows 1 attempt\(s\)/).first()).toBeVisible();
});

test("the student sees one late deduction after the automatic release time", async ({ page, request }) => {
  test.setTimeout(300_000);
  const teacher = process.env.GRADELLM_E2E_KEY;
  const student = process.env.GRADELLM_E2E_STUDENT_TOKEN;
  const tenant = process.env.GRADELLM_E2E_TENANT;
  test.skip(!teacher || !student || !tenant, "requires a disposable tenant, staff key and student token");
  const slug = `late-${randomUUID().slice(0, 8)}`;
  const staff = { Authorization: `Bearer ${teacher}`, "X-Tenant": tenant! };
  const learner = { Authorization: `Bearer ${student}`, "X-Tenant": tenant! };
  const rubric = await request.post("/api/v1/rubrics/", {
    headers: staff,
    data: {
      slug, title: "Delivery correctness", criteria: [{
        key: "delivery", title: "Delivery tests", weight: 100, modality_weights: { execution: 1 },
        checks: [{ key: "suite", title: "Test delivery", check_type: "worker", config: { worker: "sandbox.tests" } }],
      }],
    },
  });
  expect(rubric.status()).toBe(201);
  const assignment = await request.post("/api/v1/assignments/", {
    headers: staff,
    data: { slug, title: slug, default_rubric: (await rubric.json()).id, due_at: new Date(Date.now() - 30 * 3600_000).toISOString() },
  });
  expect(assignment.status()).toBe(201);
  expect((await request.put(`/api/v1/configuration/config/assignments/${slug}/`, {
    headers: staff,
    data: { config: { policy: { auto_release: true, release_delay_minutes: 1, late: { penalty_per_day: 0.1, grace_hours: 12 } } } },
  })).ok()).toBeTruthy();
  const upload = await request.post("/api/v1/submissions/", {
    headers: learner,
    data: { assignment: slug, auto_evaluate: false, files: [{ path: "test_delivery.py", content: "def test_delivery(): assert 1 + 1 == 2\n" }] },
  });
  expect(upload.status()).toBe(201);
  const queued = await request.post("/api/v1/runs/", {
    headers: staff, data: { submission: (await upload.json()).submission.id, options: { workers: ["sandbox.tests"] } },
  });
  expect(queued.status()).toBe(202);
  const queuedRun = (await queued.json()).run;
  const id = queuedRun.id;
  const url = `/api/v1/runs/${id}/`;
  await expect.poll(async () => (await (await request.get(url, { headers: staff })).json()).grade?.percentage, {
    intervals: [1000, 2500], timeout: 180_000,
  }).toBe(90);
  expect((await request.get(url, { headers: learner })).status()).toBe(404);
  await expect.poll(async () => (await request.get(url, { headers: learner })).status(), {
    intervals: [2000, 4000], timeout: 95_000,
  }).toBe(200);
  const released = (await (await request.get(url, { headers: learner })).json()).grade;
  expect(released.percentage).toBe(90);
  expect(released.adjustments).toHaveLength(1);
  expect(released.adjustments[0].points).toBe(10);
  expect(Date.parse(released.released_at) - Date.parse(queuedRun.created_at)).toBeGreaterThanOrEqual(60_000);

  await page.goto("/signin");
  await page.evaluate(([token, org]) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", org);
  }, [student!, tenant!]);
  await page.goto(`/runs/${id}`);
  await expect(page.getByText("late penalty", { exact: true })).toBeVisible();
  await expect(page.getByText(/−10\.0 points/)).toBeVisible();
  await expect(page.getByText("90%", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Override" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Evidence timeline" })).toHaveCount(0);
});

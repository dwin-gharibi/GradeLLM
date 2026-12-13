import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(!key, "Requires a seeded grading workspace");

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  await page.goto("/judge");
});

test("inspects an uploaded answer before grading and retires removed previews", async ({
  page,
}) => {
  const requests: string[] = [];
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      /\/(judge|inspect)\/$/.test(request.url())
    ) {
      requests.push(new URL(request.url()).pathname.split("/").at(-2)!);
    }
  });
  await page.getByLabel("Files", { exact: true }).setInputFiles({
    name: "answer.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Design\nThe queue retains unclaimed work."),
  });
  await page.getByRole("button", { name: "Inspect files" }).click();
  const preview = page.getByText(/The queue retains unclaimed work/).first();
  await expect(preview).toBeVisible();
  expect(requests).toEqual(["inspect"]);
  await page.getByRole("button", { name: "Remove answer.md" }).click();
  await expect(preview).toHaveCount(0);
  await expect(
    page.getByRole("textbox", { name: "Content", exact: true }),
  ).toBeVisible();
});

test("switching languages, searching and undoing preserve the answer", async ({
  page,
}) => {
  const editor = page.getByRole("textbox", { name: "Content", exact: true });
  const language = page.getByLabel("Editor language");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await expect(language).toHaveValue("python");
  await editor.focus();
  await page.keyboard.type("def sum_pair(a, b):");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("return a + b");
  await expect(editor.locator(".cm-line")).toHaveCount(2);
  await expect(
    editor
      .locator("span")
      .filter({ hasText: /^return$/ })
      .first(),
  ).toBeVisible();
  await button("Undo").click();
  await expect(editor).not.toContainText("return a + b");
  await button("Redo").click();
  await expect(editor).toContainText("return a + b");
  await button("Find in editor").click();
  const search = page.locator(".cm-search input[name=search]");
  await search.pressSequentially("sum_pair");
  await expect(editor.locator(".cm-searchMatch").first()).toBeVisible();
  await search.press("Escape");
  await language.selectOption("typescript");
  await button("Text").click();
  await expect(language).toHaveCount(0);
  await expect(editor).toContainText("return a + b");
  await button("Code").click();
  await expect(language).toHaveValue("typescript");
  await expect(editor).toContainText("sum_pair");
});

test("copies one saved criterion into an offline profile and detaches a changed scale", async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  const slug = "sample-scale-" + randomUUID();
  const rubricPath = "/api/v1/rubrics/";
  const profilePath = "/api/v1/judge-profiles/";
  const criterion = {
    key: "trend",
    title: "Describe the trend",
    description: "Does the answer compare April and May visits?",
    weight: 6.5,
    judge_prompt: "Look for counts and units for both months.",
    score_anchors: [
      { score: 6.5, rationale: "Both months and units are stated." },
      { score: 0, rationale: "Neither value is stated." },
    ],
    modality_weights: { judge: 1 },
  };
  const created = await request.post(rubricPath, {
    headers,
    data: {
      slug,
      title: "Library visits",
      total_points: 10,
      criteria: [
        criterion,
        {
          key: "change",
          title: "Explain the change",
          weight: 3.5,
          modality_weights: { judge: 1 },
        },
      ],
    },
  });
  expect(created.status()).toBe(201);
  const rubric = await created.json();
  let profileId = "";
  try {
    const createdProfile = await request.post(profilePath, {
      headers,
      data: {
        slug,
        title: "Offline practice",
        base_judge: "heuristic",
        instructions: "Check the learner's evidence.",
      },
    });
    expect(createdProfile.status()).toBe(201);
    profileId = (await createdProfile.json()).id;
    await page.goto("/judge?profile=" + profileId);
    await expect(page.getByLabel("Judge profile", { exact: true })).toHaveValue(
      profileId,
    );
    const question = page.getByLabel("Criterion", { exact: true });
    const points = page.getByLabel("Out of");
    const answer = page.getByLabel("Content", { exact: true });
    const guidance = page.getByLabel("Guidance", { exact: true });
    await question.fill("Draft question");
    await answer.fill("Visits rose from 120 in April to 150 in May.");
    const dialog = page.getByRole("dialog", { name: "Use rubric criterion" });
    async function apply() {
      await page.getByRole("button", { name: "Use rubric criterion" }).click();
      await dialog.getByLabel("Find a rubric").fill(slug);
      await expect(dialog.getByLabel("Rubric version")).toHaveValue(rubric.id);
      await dialog
        .getByLabel("Scoring criterion")
        .selectOption(rubric.criteria[0].id);
      await expect(
        dialog.getByRole("region", { name: "Criterion preview" }),
      ).toContainText(criterion.score_anchors[0].rationale);
      await dialog.getByRole("button", { name: "Apply criterion" }).click();
      await expect(dialog).toBeHidden();
    }
    await apply();
    await expect(question).toHaveValue(criterion.description);
    await expect(points).toHaveValue("6.5");
    await page.getByText("Guidance and seed", { exact: true }).click();
    await expect(guidance).toHaveValue(criterion.judge_prompt);

    async function judge() {
      const response = page.waitForResponse(
        (reply) =>
          reply.url().endsWith("/api/v1/judge/") &&
          reply.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Judge it", exact: true }).click();
      const reply = await response;
      expect(reply.status()).toBe(200);
      await expect(page.getByText(/One judge responded/)).toBeVisible();
      return reply.request().postDataJSON();
    }
    expect(await judge()).toMatchObject({
      title: criterion.title,
      key: criterion.key,
      criterion: criterion.description,
      guidance: criterion.judge_prompt,
      anchors: criterion.score_anchors,
      max_score: 6.5,
      judge_profile: profileId,
    });
    await points.fill("5");
    await expect(guidance).toHaveValue("");
    await expect(page.getByText(/Score anchors/)).toHaveCount(0);
    const detached = await judge();
    for (const field of ["title", "key", "anchors", "guidance"])
      expect(detached).not.toHaveProperty(field);
    expect(detached.max_score).toBe(5);
    await apply();
    await question.fill("Score the explanation instead.");
    await expect(page.getByText(/Score anchors/)).toHaveCount(0);
    await apply();
    await page.getByRole("button", { name: "Clear criterion" }).click();
    await expect(question).toHaveValue("");
    await expect(points).toHaveValue("10");
    await expect(answer).toContainText("120 in April");
    const saved = await request.get(rubricPath + rubric.id + "/", { headers });
    expect((await saved.json()).criteria).toEqual(rubric.criteria);
  } finally {
    if (profileId)
      await request.delete(profilePath + profileId + "/", { headers });
    await request.delete(rubricPath + rubric.id + "/", { headers });
  }
});

test("image OCR leaves recording requirements independent", async ({
  page,
}) => {
  await page
    .getByLabel("Criterion", { exact: true })
    .fill("Check both sources.");
  await page.getByRole("checkbox", { name: /heuristic/ }).check();
  const upload = page.getByLabel("Files", { exact: true });
  const judge = page.getByRole("button", { name: "Judge it", exact: true });
  const mode = page.getByLabel("Image evidence", { exact: true });
  const language = page.getByLabel("OCR language", { exact: true });
  await upload.setInputFiles({
    name: "notes.png",
    mimeType: "image/png",
    buffer: Buffer.from("image selection"),
  });
  await expect(mode).toHaveValue("native");
  await expect(judge).toBeDisabled();
  await mode.selectOption("ocr");
  await expect(language).toHaveValue("eng");
  await language.selectOption("eng+fas");
  await expect(judge).toBeEnabled();
  await upload.setInputFiles({
    name: "speech.wav",
    mimeType: "audio/wav",
    buffer: Buffer.from("audio selection"),
  });
  await expect(judge).toBeDisabled();
  await page.getByLabel("Recording evidence").selectOption("sampled");
  await expect(judge).toBeEnabled();
  await upload.setInputFiles({
    name: "slides.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("video selection"),
  });
  await expect(language).toHaveValue("eng+fas");
  await expect(judge).toBeDisabled();
  await page.getByRole("button", { name: "Remove slides.mp4" }).click();
  await expect(judge).toBeEnabled();
  await mode.selectOption("native");
  await expect(language).toHaveCount(0);
  await expect(judge).toBeDisabled();
});

test("a printed answer keeps its OCR provenance from preview to offline grading", async ({
  page,
}) => {
  test.setTimeout(60_000);
  const encoded = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 180;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "black";
    ctx.font = "64px sans-serif";
    ctx.fillText("Library visits in May: 150", 32, 110);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  await page
    .getByLabel("Criterion", { exact: true })
    .fill("Does the answer give May visits?");
  await page.getByRole("checkbox", { name: /heuristic/ }).check();
  await page.getByLabel("Files", { exact: true }).setInputFiles({
    name: "answer.png",
    mimeType: "image/png",
    buffer: Buffer.from(encoded, "base64"),
  });
  await page.getByLabel("Image evidence").selectOption("ocr");
  const inspection = page.waitForResponse(
    (response) =>
      response.url().endsWith("/inspect/") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Inspect files" }).click();
  const preview = await inspection;
  const options = { image_mode: "ocr", ocr_language: "eng" };
  expect(preview.request().postDataJSON()).toMatchObject(options);
  const judge = page.getByRole("button", { name: "Judge it", exact: true });
  if (preview.status() === 400) {
    expect((await preview.json()).files).toContain("Local OCR is unavailable");
    await expect(
      page.getByText(/Local OCR is unavailable/).first(),
    ).toBeVisible();
    await expect(judge).toBeDisabled();
    return;
  }
  expect(preview.status()).toBe(200);
  const text = page.getByLabel("Extracted text from answer.png");
  await expect(text).toContainText("150");
  const grading = page.waitForResponse(
    (response) =>
      response.url().endsWith("/judge/") &&
      response.request().method() === "POST",
  );
  await judge.click();
  const feedback = await grading;
  expect(feedback.request().postDataJSON()).toMatchObject({
    ...options,
    judges: ["heuristic"],
  });
  expect(feedback.status()).toBe(200);
  const evidence = page.getByRole("list", { name: "Inspected files" });
  await expect(evidence).toContainText("OCR text only · English");
  await page.getByLabel("OCR language").selectOption("ara");
  await expect(text).toHaveCount(0);
  await expect(evidence).toHaveCount(0);
});

test("a narrow screen keeps controls in reach and editing retires stale feedback", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.getByLabel("Start with an example").selectOption("Code");
  const editor = page.getByLabel("Content", { exact: true });
  await editor.fill("def square(x): return x * x");
  await page.getByRole("checkbox", { name: /heuristic/ }).check();
  await page.getByRole("button", { name: "Judge it", exact: true }).click();
  const result = page.getByText(/of 10$/);
  await expect(result).toBeVisible();
  await page.getByLabel("Editor language").selectOption("javascript");
  await expect(result).toBeVisible();
  await editor.fill("const square = x => x*x");
  await expect(result).toHaveCount(0);
  await page.getByText("Guidance and seed", { exact: true }).click();
  await page.getByLabel("Random seed").fill("1.5");
  await expect(
    page.getByRole("button", { name: "Judge it", exact: true }),
  ).toBeDisabled();
  await expect(page.getByText(/Enter a whole number/)).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

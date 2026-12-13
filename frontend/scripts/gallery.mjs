import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const origin = new URL(process.env.BASE_URL || "http://127.0.0.1:3000").origin;
const out = process.env.OUT_DIR || path.resolve("../docs/assets/screenshots");
const publicGuides = process.env.OUT_DIR || path.resolve("public/guides");
const inGuides = new Set([
  "judging-editor",
  "roles-comparison",
  "push-destinations",
  "graded-submission",
  "rubric-weights",
]);
await mkdir(publicGuides, { recursive: true });
const tenant = process.env.GALLERY_TENANT;
const key = process.env.GRADELLM_KEY;
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 910 },
  colorScheme: "light",
  reducedMotion: "reduce",
  locale: "en-US",
  timezoneId: "UTC",
});
const missing = new Set();
function checkAsset(request) {
  if (["stylesheet", "script", "font"].includes(request.resourceType())) {
    missing.add(new URL(request.url()).pathname);
  }
}
page.on("requestfailed", checkAsset);
page.on("response", (response) => {
  if (response.status() >= 400) checkAsset(response.request());
});
const open = async (url) => {
  missing.clear();
  const response = await page.goto(origin + url, {
    waitUntil: "networkidle",
    timeout: 55000,
  });
  if (!response?.ok() || new URL(page.url()).origin !== origin)
    throw new Error(`Could not open ${url} on the preview server.`);
  await page.locator('html[data-theme="light"]').waitFor();
  await page.evaluate(() => document.fonts.ready);
  if (missing.size)
    throw new Error(`Missing page assets on ${url}: ${[...missing].join(", ")}`);
};
const align = (locator, inset) =>
  locator.first().evaluate((e, offset) => {
    e.scrollIntoView();
    window.scrollBy(0, -offset);
  }, inset);
const capture = async (name, target) => {
  await page.mouse.move(1, 1);
  await page.waitForTimeout(400);
  const opts = {
    path: path.join(inGuides.has(name) ? publicGuides : out, name + ".jpg"),
    quality: 91,
    type: "jpeg",
    animations: "disabled",
    caret: "hide",
  };
  if (target) await target.screenshot(opts);
  else await page.screenshot(opts);
  console.log("Captured", name);
};
try {
  await page.addInitScript(() =>
    localStorage.setItem("gradellm:theme", "light"),
  );
  await open("/");
  const height = Math.ceil(
    await page
      .locator("#integrations")
      .evaluate((e) => e.getBoundingClientRect().top),
  );
  await page.setViewportSize({ width: 1440, height });
  await capture("grading-overview");
  await page.setViewportSize({ width: 1440, height: 910 });
  await page
    .locator("#integrations")
    .getByRole("button", { name: "Moodle" })
    .click();
  await capture("connected-course", page.locator("#integrations"));
  await capture("rubric-weights", page.locator("#rubric-weights"));
  await page
    .locator("#grade-review")
    .getByRole("button", { name: "Evidence" })
    .click();
  await capture("instructor-review", page.locator("#grade-review"));
  await capture("sample-feedback", page.locator("#example"));
  await open("/docs");
  await capture("documentation");
  await open("/docs/system-design");
  await capture("system-design");
  await open("/docs/connectors?connector=gitlab");
  await page.getByRole("searchbox", { name: "Search connectors" }).waitFor();
  await capture("connector-setup");
  await open("/docs/multipart");
  await capture("multipart");
  await open("/docs/api#saved-grades");
  await page.locator("#saved-grades").evaluate((e) => e.scrollIntoView());
  await capture("api-reference");
  if (key && tenant) {
    await page.addInitScript(
      ([token, workspace, site]) => {
        if (location.origin !== site) return;
        localStorage.setItem("gradellm.token", token);
        localStorage.setItem("gradellm.tenant", workspace);
      },
      [key, tenant, new URL(origin).origin],
    );
    await open("/");
    const activity = page.getByText("Grading activity", { exact: true });
    await activity.first().waitFor();
    const chart = page
      .locator("section.panel")
      .filter({ has: activity })
      .last();
    const bottom = await chart.evaluate((el) =>
      Math.ceil(el.getBoundingClientRect().bottom + 25),
    );
    await page.setViewportSize({ width: 1440, height: bottom });
    await capture("overview");
    await capture("grading-activity", chart);
    await page.setViewportSize({ width: 1440, height: 960 });
    for (const [url, name] of [
      ["/rubrics", "rubric-library"],
      ["/settings/sandboxes", "sandbox-providers"],
      ["/settings", "settings-index"],
      ["/settings/gateway", "gateway-usage"],
      ["/integrations", "integration-routes"],
      ["/integrations?view=catalog&task=push", "push-destinations"],
    ]) {
      await open(url);
      await capture(name);
    }
    await open("/learners");
    await page.getByLabel("Search learners").fill("@example.edu");
    await page.getByText("student004@example.edu", { exact: true }).first().waitFor();
    await capture("learner-directory");
    await open("/submissions");
    await page.getByRole("searchbox").first().fill("Ada Lovelace");
    await page
      .getByRole("button", { name: /Read submission from .*Ada Lovelace/ })
      .first()
      .click();
    await page
      .getByRole("button", { name: /^lru\.py/ })
      .first()
      .click();
    await page.getByLabel("Find in file").waitFor();
    await page.getByText(/A bounded LRU cache/).first().waitFor();
    await page.setViewportSize({ width: 1440, height: 1110 });
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await capture("submission-reader");
    await page.setViewportSize({ width: 1440, height: 960 });
    await open("/settings/access");
    await align(
      page.getByRole("heading", { name: /What each role can do/ }),
      47,
    );
    await capture("roles-comparison");
    await open("/judge");
    await page
      .getByLabel("Criterion")
      .fill(
        "Does the function find the first pair of indices that sum to the target? Check how it handles duplicate values.",
      );
    const previewJudge = page.getByRole("checkbox", { name: /heuristic/ });
    if (await previewJudge.isVisible()) await previewJudge.check();
    await page
      .getByRole("textbox", { name: "Content", exact: true })
      .fill(
        'def two_sum(values: list[int], target: int):\n    """Find a matching pair in one pass."""\n    seen = {}\n    for index, value in enumerate(values):\n        complement = target - value\n        if complement in seen:\n            return seen[complement], index\n        seen[value] = index\n    return None',
      );
    await page.getByText("Scoring", { exact: true }).first().click();
    await page.evaluate(() => window.scrollTo(0, 0));
    await capture("judging-editor");
    const runs = await page.request.get(origin + "/api/v1/runs/?page_size=100", {
      headers: { Authorization: "Bearer " + key, "X-Tenant": tenant },
      maxRedirects: 0,
    });
    if (!runs.ok()) throw new Error(`Could not read practice runs (${runs.status()}).`);
    const { results } = await runs.json();
    const demo = results.filter(
      (row) => row.assignment_title === "Implement an LRU cache" && row.grade,
    );
    const run = demo.find((row) => row.learner_name === "Ada Lovelace");
    if (!run) throw Error("The gallery needs the graded seed_demo submission.");
    const baseline = demo.find((row) => row.learner_name === "Sara Yilmaz");
    if (!baseline) throw new Error("The gallery needs the graded seed_cohort baseline.");
    await open(`/compare?left=${baseline.id}&right=${run.id}`);
    await page.getByText("Correctness", { exact: true }).first().waitFor();
    await capture("compare-runs");
    await open("/runs/" + run.id);
    const nav = page.getByRole("navigation", { name: "Run detail" });
    await page
      .getByText("Points by criterion", { exact: true })
      .first()
      .waitFor();
    await capture("graded-submission");
    await nav.evaluate((e) => {
      e.scrollIntoView();
      window.scrollBy(0, -40);
    });
    await capture("score-breakdown");
    await nav.getByRole("button", { name: "Judge arena" }).click();
    await page.getByRole("heading", { name: "Judge arena" }).first().waitFor();
    await nav.evaluate((e) => {
      e.scrollIntoView();
      window.scrollBy(0, -40);
    });
    await capture("judge-arena");
  }
} finally {
  await browser.close();
}

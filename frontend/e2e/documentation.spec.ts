import { writeFileSync } from "node:fs";
import index from "../src/app/docs/sections.json";
import { expect, test } from "@playwright/test";
import { guides, guideUrl } from "../src/app/docs/guides";
import AxeBuilder from "@axe-core/playwright";

test("documentation search, sample copying and public API navigation", async ({
  page,
  context,
  baseURL,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {
    origin: baseURL,
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Docs", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "GradeLLM guide",
  );
  await expect(page).toHaveURL(/\/docs$/);
  await page
    .getByRole("link", { name: "Grade a solution", exact: true })
    .click();
  await expect(page).toHaveURL(/\/docs\/first-grade$/);
  await page.getByRole("button", { name: "Copy Python", exact: true }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(
    "return a + b",
  );
  await page.keyboard.press("/");
  const input = page.getByRole("searchbox", { name: "Search guides" });
  await expect(input).toBeFocused();
  await input.fill("Bearer");
  await input.press("Enter");
  await expect(page).toHaveURL(/\/docs\/api$/);
  await expect(
    page.getByText("Connect to a workspace", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("main")).toContainText("POST /api/v1/judge/");
  await expect(
    page.getByRole("navigation", { name: "Main", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Open illustrated guide" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  const result = await new AxeBuilder({ page }).analyze();
  expect(
    result.violations
      .filter((item) => ["critical", "serious"].includes(item.impact || ""))
      .map((v) => v.id),
  ).toEqual([]);
});
test("all guide pages fit a small phone and work without a session", async ({
  page,
}) => {
  test.setTimeout(150000);
  const sections: Record<string, Record<string, string>> = {};
  await page.setViewportSize({ width: 320, height: 760 });
  for (const entry of guides) {
    const guide = guideUrl(entry).slice("/docs".length);
    const r = await page.goto("/docs" + guide);
    expect(r?.status()).toBe(200);
    await expect(page.locator("main h1")).toBeVisible();
    const headings = page.locator("main article h2");
    await expect(headings.first()).toBeVisible();
    sections[entry.slug] = await page
      .locator("article[data-guide] h2[id]")
      .evaluateAll((nodes) =>
        Object.fromEntries(
          nodes.map((h) => [
            h.id,
            h.textContent?.replace(/\s+/g, " ").trim() ?? "",
          ]),
        ),
      );
    if (guide) {
      await page
        .locator("main details > summary")
        .filter({ hasText: "On this page" })
        .click();
      const topics = page
        .getByRole("navigation", { name: "On this page" })
        .getByRole("link");
      await expect(topics).toHaveCount(await headings.count());
      const ids = await headings.evaluateAll((nodes) => nodes.map((h) => h.id));
      expect(new Set(ids).size).toBe(ids.length);
      expect(ids).not.toContain("");
      expect(
        await topics.evaluateAll((links) =>
          links.map((l) => l.getAttribute("href")),
        ),
      ).toEqual(ids.map((id) => "#" + id));
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      guide,
    ).toBeLessThanOrEqual(320);
    if (
      [
        "/grading",
        "/inputs",
        "/results",
        "/integrations",
        "/workspace",
      ].includes(guide)
    ) {
      const preview = page.locator('article figure img[src^="/guides/"]');
      await preview.scrollIntoViewIfNeeded();
      await expect
        .poll(() =>
          preview.evaluate((el) => (el as HTMLImageElement).naturalWidth),
        )
        .toBe(1440);
    }
    await page.getByRole("button", { name: "Browse guides" }).click();
    await expect(
      page.getByRole("link", { name: "API reference", exact: true }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(
      page.getByRole("button", { name: "Browse guides" }),
    ).toBeFocused();
  }
  expect((await page.request.get("/docs/not-a-guide")).status()).toBe(404);
  if (process.env.UPDATE_DOCS_INDEX === "1") {
    writeFileSync(
      "src/app/docs/sections.json",
      JSON.stringify(sections, null, 2) + "\n",
    );
  } else {
    expect(
      sections,
      "Regenerate docs search with UPDATE_DOCS_INDEX=1 and this test",
    ).toEqual(index);
  }
});

test("find an upload example, copy the form and follow the release guide", async ({
  page,
  context,
  baseURL,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {
    origin: baseURL,
  });
  await page.goto("/docs");
  const search = page.getByRole("searchbox", { name: "Search guides" });
  await search.fill("multipart");
  await search.press("Enter");
  await expect(page).toHaveURL(/\/docs\/multipart$/);
  await page.getByText("On this page", { exact: true }).click();
  await page
    .getByRole("navigation", { name: "On this page" })
    .getByRole("link", { name: "Upload with cURL" })
    .click();
  await expect(page).toHaveURL(/#curl$/);
  await expect(page.locator("#curl")).toBeInViewport();
  await page.getByRole("button", { name: "Copy cURL · upload" }).click();
  const example = await page.evaluate(() => navigator.clipboard.readText());
  expect(example.match(/files=@/g)).toHaveLength(2);
  expect(example).toContain("auto_evaluate=false");
  expect(example).toContain("inline_files=");
  await page
    .getByRole("navigation", { name: "Continue reading" })
    .getByRole("link", { name: /Signed webhooks/ })
    .click();
  await expect(page).toHaveURL(/\/docs\/webhooks$/);
  await expect(page.locator("#verification")).toBeAttached();
  await expect(page.locator("article")).toContainText("X-GradeLLM-Signature");
});

test("browse illustrated categories, switch to compact view and open a guide", async ({
  page,
}) => {
  await page.goto("/docs");
  const categories = page.getByRole("navigation", { name: "Guide categories" });
  await categories.getByRole("button", { name: "Assessment design" }).click();
  await expect(
    page.getByText("Design tests that catch mistakes", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Compact view", exact: true }).click();
  await expect(categories.locator("svg")).toHaveCount(0);
  await categories.getByRole("button", { name: "Review", exact: true }).click();
  await page
    .getByRole("link", { name: /Investigate a flagged submission/ })
    .click();
  await expect(page).toHaveURL(/\/docs\/integrity$/);
  const search = page.getByRole("searchbox", { name: "Search guides" });
  await search.fill("rotate");
  await expect(
    page.getByRole("navigation", { name: "Documentation" }),
  ).toContainText("Rotate or revoke access");
  await search.press("Enter");
  await expect(page).toHaveURL(/\/docs\/access$/);
});

test("system design follows an attempt through six services", async ({
  page,
}) => {
  await page.goto("/docs/system-design");
  const route = page.getByRole("group", { name: "Stages of a grading run" });
  const stages = route.getByRole("button");
  await expect(stages).toHaveCount(6);
  for (const [i, label] of [
    "Console and API",
    "PostgreSQL and file storage",
    "Redis and Celery",
    "Worker and sandbox",
    "Judges and scoring",
    "Review and delivery",
  ].entries()) {
    await stages.nth(i).click();
    await expect(stages.nth(i)).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("#stage-description")).toContainText(label);
  }
  await page.getByRole("link", { name: "Kubernetes service map" }).click();
  await expect(page).toHaveURL(/#kubernetes$/);
  const map = page.getByRole("link", { name: /Open full-size diagram/ });
  await expect(map).toHaveAttribute("href", "/guides/grade-system.webp");
  const chart = map.getByRole("img");
  await expect(chart).toHaveAttribute(
    "src",
    "/guides/grade-system-overview.svg",
  );
  await chart.scrollIntoViewIfNeeded();
  await expect
    .poll(() => chart.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(1000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect
    .poll(() => chart.evaluate((img: HTMLImageElement) => img.currentSrc))
    .toContain("/guides/grade-system-overview.png");
  await chart.evaluate((img: HTMLImageElement) => img.decode());
});

test("search opens a section directly and keeps it clear of the header", async ({
  page,
}) => {
  await page.goto("/docs");
  const input = page.getByRole("searchbox", { name: "Search guides" });
  await input.fill("two reviewers scored");
  await expect(
    page.locator("#docs-navigation a[data-match=true]"),
  ).toHaveAttribute("href", "/docs/agents#live-example");
  await input.press("Enter");
  await expect(page).toHaveURL(/\/docs\/agents#live-example$/);
  await expect(page.locator("#live-example")).toBeInViewport();
  await page
    .getByText("The distance was 42 metres.", { exact: false })
    .first()
    .click();
  await expect(
    page.getByText("Missing · seconds", { exact: false }).first(),
  ).toBeVisible();
});

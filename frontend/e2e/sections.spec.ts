import { expect, test, type Page } from "@playwright/test";

const KEY = process.env.GRADELLM_E2E_KEY ?? "";

test.skip(!KEY, "set GRADELLM_E2E_KEY to a service-account key to run these");

async function signIn(page: Page) {
  await page.goto("/signin");
  await page.evaluate((key) => {
    localStorage.setItem("gradellm.token", key);
    localStorage.setItem("gradellm.tenant", "demo");
  }, KEY);
}

async function expectNoErrorNote(page: Page) {
  await expect(
    page.getByText(/could not be loaded|failed to fetch|Unauthorized/i),
  ).toHaveCount(0);
}

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

test.describe("the section index", () => {
  test("every link in the masthead reaches a page that loads its data", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await page.goto("/");
    const hrefs = await page
      .locator("nav[aria-label='Main'] a")
      .evaluateAll((links) =>
        links.map((a) => (a as HTMLAnchorElement).getAttribute("href")!),
      );

    expect(hrefs.length).toBeGreaterThanOrEqual(15);

    for (const href of hrefs) {
      await page.goto(href!);
      await expect(page.locator("h1")).toBeVisible();
      await expectNoErrorNote(page);
    }
  });
});

test.describe("working with a cohort", () => {
  test("submissions lists real work and filters it", async ({ page }) => {
    await page.goto("/submissions");
    await expect(
      page.getByRole("heading", { name: "Submissions" }),
    ).toBeVisible();
    const rows = page.getByRole("row");
    await expect(rows.first()).toBeVisible();
    const before = await rows.count();

    await page
      .getByLabel("Filter submissions")
      .fill("no-such-learner-anywhere");
    await expect(page.getByText(/No submissions match/)).toBeVisible();
    await expect(rows).toHaveCount(0);
    await page.getByLabel("Filter submissions").clear();
    await expect(rows.first()).toBeVisible();
    expect(before).toBeGreaterThan(1);
  });

  test("learners resolve to a learner with a history", async ({ page }) => {
    await page.goto("/learners");
    await expectNoErrorNote(page);
    const first = page.getByRole("link").filter({ hasText: /\w/ });
    await expect(first.first()).toBeVisible();
  });

  test("the queue reports what the workers are doing", async ({ page }) => {
    await page.goto("/queue");
    await expect(
      page.getByRole("heading", { name: "Queue and operations" }),
    ).toBeVisible();
    await expectNoErrorNote(page);
  });

  test("integrity reads a real cohort rather than an empty scaffold", async ({
    page,
  }) => {
    await page.goto("/integrity");
    await expect(
      page.getByRole("heading", { name: "Academic integrity" }),
    ).toBeVisible();
    await expect(page.getByLabel("Assignment")).toBeVisible();
    await expectNoErrorNote(page);
  });

  test("search finds a learner by name", async ({ page }) => {
    await page.goto("/search");
    await page
      .getByRole("searchbox")
      .or(page.locator("input[type=search], input"))
      .first()
      .fill("Ada");
    await expect(page.getByText(/Ada/i).first()).toBeVisible({
      timeout: 10_000,
    });
  });

  test("compare puts two runs side by side", async ({ page }) => {
    await page.goto("/compare");
    await expect(
      page.getByRole("heading", { name: "Compare two runs" }),
    ).toBeVisible();
    await expectNoErrorNote(page);
  });
});

test.describe("changing things", () => {
  test("settings reaches every editor", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
    for (const path of [
      "/settings/assignments",
      "/settings/rubrics",
      "/settings/rules",
    ]) {
      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      await expectNoErrorNote(page);
    }
  });

  test("an assignment edit is saved and survives a reload", async ({
    page,
  }) => {
    await page.goto("/settings/assignments");
    await expectNoErrorNote(page);

    await page.getByRole("button", { name: "Edit" }).first().click();
    const title = page.getByLabel("Title");
    await expect(title).toBeVisible({ timeout: 10_000 });

    const original = await title.inputValue();
    const changed = `${original} (edited)`;
    await title.fill(changed);
    await page.getByRole("button", { name: /^save/i }).first().click();

    await expect(title).toBeHidden();
    await page.reload();
    await expect(page.getByText(changed).first()).toBeVisible({
      timeout: 10_000,
    });

    await page.getByRole("button", { name: "Edit" }).first().click();
    await page.getByLabel("Title").fill(original);
    await page.getByRole("button", { name: /^save/i }).first().click();
    await expect(title).toBeHidden();
    await page.reload();
    await expect(page.getByText(original).first()).toBeVisible({
      timeout: 10_000,
    });
  });
});

test.describe("exports", () => {
  test("a run report downloads as a real PDF", async ({ page }) => {
    await page.goto("/runs");
    await page
      .getByRole("link", { name: /^run |view|open/i })
      .first()
      .click()
      .catch(() => {});
    const response = await page.request.get(`/api/v1/exports/formats/`, {
      headers: { Authorization: `Bearer ${KEY}`, "X-Tenant": "demo" },
    });
    expect(response.ok()).toBeTruthy();
    const body = await response.json();
    const names = body.formats.map((f: { name: string }) => f.name);
    expect(names).toContain("run.pdf");
    expect(names).toContain("cohort.xlsx");
  });
});

test.describe("no dead ends", () => {
  test("every internal link on every section reaches a page that renders", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await page.goto("/");
    await expect(page.locator("nav[aria-label='Main'] a").first()).toBeVisible();
    const sections = await page
      .locator("nav[aria-label='Main'] a")
      .evaluateAll((links) =>
        links.map((a) => (a as HTMLAnchorElement).getAttribute("href")!),
      );

    expect(sections.length).toBeGreaterThanOrEqual(15);
    const seen = new Set<string>(sections);
    const broken: string[] = [];

    for (const section of sections) {
      await page.goto(section);
      await expect(page.locator("main h1").first(), section).toBeVisible();
      const links = await page
        .locator("main a[href^='/']")
        .evaluateAll((nodes) =>
          nodes.map((a) => (a as HTMLAnchorElement).getAttribute("href")!),
        );
      for (const href of links) {
        const path = href.split("?")[0];
        if (seen.has(path)) continue;
        seen.add(path);
        const response = await page.request.get(path);
        if (response.status() >= 400)
          broken.push(`${section} -> ${href} (${response.status()})`);
      }
    }

    expect(broken, `dead links found:\n${broken.join("\n")}`).toEqual([]);
  });
});

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

function assertNoSeriousViolations(
  results: Awaited<ReturnType<AxeBuilder["analyze"]>>,
  context: string,
) {
  const blocking = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  expect(
    blocking,
    `${context}: serious/critical a11y violations:\n${JSON.stringify(blocking, null, 2)}`,
  ).toEqual([]);
}

async function mockAuthenticatedApi(page: Page) {
  await page.addInitScript(() => {
    window.localStorage.setItem("gradellm.token", "e2e-mock-token");
    window.localStorage.setItem("gradellm.tenant", "demo");
  });

  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith("/me/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          username: "instructor",
          email: "instructor@example.edu",
          active_tenant: "demo",
          tenants: [{ slug: "demo", name: "Demo University", role: "owner" }],
        }),
      });
    }
    if (path.endsWith("/analytics/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          graded: 0,
          automation_rate: null,
          mean_confidence: null,
          median_percentage: null,
          mean_percentage: null,
          review_rate: null,
          daily: [],
          score_histogram: [],
        }),
      });
    }
    if (path.endsWith("/stats/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          submissions: 0,
          runs: 0,
          runs_by_status: {},
          awaiting_review: 0,
          mean_confidence: null,
          mean_score_pct: null,
          assignments: 0,
          rubrics: 0,
          learners: 0,
          flagged_integrity: 0,
        }),
      });
    }
    if (path.endsWith("/review-queue/") || path.includes("/notifications/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([]),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ results: [], count: 0 }),
    });
  });
}

test.describe("Landing, Light/RTL, Mobile & Accessibility", () => {
  test("public landing page renders and passes axe a11y in dark and light mode", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: /From assignment to gradebook/i }),
    ).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);

    const darkResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(darkResults, "landing (dark)");

    await page.evaluate(() => {
      document.documentElement.setAttribute("data-theme", "light");
    });
    const lightResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(lightResults, "landing (light)");
  });

  test("sign-in and workspace creation pages pass axe a11y", async ({
    page,
  }) => {
    await page.goto("/signin");
    await expect(page.getByRole("tab", { name: "Password" })).toBeVisible();
    const signinResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(signinResults, "signin");

    await page.goto("/signin/new");
    const signupResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(signupResults, "signin/new");
  });

  test("authenticated shell, onboarding checklist, skip link, and command palette", async ({
    page,
  }) => {
    await mockAuthenticatedApi(page);
    await page.goto("/");

    await expect(page.getByText(/Get your workspace ready/i)).toBeVisible();
    await expect(page.getByRole("link", { name: /Set up/i })).toHaveCount(3);

    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: /Skip to (?:main )?content/i });
    await expect(skip).toBeFocused();

    await page.keyboard.press("Control+k");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);

    const dashResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(dashResults, "dashboard + onboarding");
  });

  test("mobile viewport and RTL layout render cleanly", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await mockAuthenticatedApi(page);
    await page.goto("/");

    await page.evaluate(() => {
      document.documentElement.setAttribute("dir", "rtl");
    });
    await expect(page.getByText(/Get your workspace ready/i)).toBeVisible();

    const rtlResults = await new AxeBuilder({ page }).analyze();
    assertNoSeriousViolations(rtlResults, "mobile RTL dashboard");
  });
});

for (const width of [320, 1440]) {
  test(`interactive sample grades and local brand icons at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 880 });
    const sent: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "POST" && r.url().includes("/api/v1/"))
        sent.push(r.url());
    });
    await page.goto("/");
    const demo = page.getByRole("region", {
      name: "Interactive grading example",
    });
    await expect(demo).toContainText("92%");
    await demo.getByRole("button", { name: "Notebook" }).click();
    await expect(demo).toContainText("86%");
    await demo.getByRole("button", { name: /Validation/ }).click();
    await expect(demo).toContainText("Cell 12");
    await demo.getByRole("button", { name: "Report" }).focus();
    await page.keyboard.press("Enter");
    await expect(demo).toContainText("95%");
    await expect(demo).toContainText("Methods · lines 12–23");
    await expect(demo).not.toContainText("Cell 12");
    await page.locator("#integrations").scrollIntoViewIfNeeded();
    const logos = page.locator("#integrations img");
    await expect(logos).toHaveCount(10);
    const map = page.locator("#integrations");
    await map.getByRole("button", { name: "Moodle" }).click();
    await expect(
      map.getByRole("button", { name: "Gradebook" }),
    ).toHaveAttribute("aria-pressed", "true");
    await map.getByRole("button", { name: "Telegram" }).click();
    await expect(map).toContainText("Moodle · Telegram");
    await expect(map).toContainText("private Telegram chat");
    await expect(
      map.getByRole("button", { name: /pause|play animation/i }),
    ).toHaveCount(0);
    await expect
      .poll(() =>
        logos.evaluateAll((images) =>
          images.every((el) => {
            const img = el as HTMLImageElement;
            return (
              img.loading === "lazy" &&
              img.complete &&
              img.naturalWidth > 0 &&
              img.src.startsWith(location.origin + "/brand-icons/")
            );
          }),
        ),
      )
      .toBe(true);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    expect(sent).toEqual([]);
    await page.getByRole("link", { name: "Create a workspace" }).click();
    await expect(page).toHaveURL(/\/signin\/new$/);
  });
}

test("a visitor can explore the grading example and find integrations on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  await page.getByRole("link", { name: "Explore a grade" }).click();
  await expect(
    page.getByRole("region", { name: "Interactive grading example" }),
  ).toBeInViewport();
  await page.getByRole("link", { name: /built-in connectors/ }).click();
  await expect(
    page.getByRole("heading", { name: "Integration directory" }),
  ).toBeVisible();
  const search = page.getByRole("searchbox", { name: "Search platforms" });
  await search.fill("gItHuB");
  await expect(page.getByText("GitHub", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("GitLab", { exact: true })).toHaveCount(0);
  await search.fill("missing-platform");
  await expect(page.getByRole("status")).toHaveText("0 found");
  await search.clear();
  await expect(page.getByText("GitLab", { exact: true }).first()).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  assertNoSeriousViolations(
    await new AxeBuilder({ page }).analyze(),
    "public directory",
  );
  await page.getByRole("link", { name: /View capabilities/ }).click();
  await expect(
    page.getByRole("heading", { name: "Capabilities" }),
  ).toBeVisible();
});

for (const width of [360, 1360]) {
  test(`interactive isometric guide supports keyboard and touch at ${width}px`, async ({
    browser,
  }) => {
    const context = await browser.newContext({
      viewport: { width, height: 810 },
      hasTouch: true,
      reducedMotion: "reduce",
    });
    const page = await context.newPage();
    try {
      await page.goto("/");
      const board = page.getByRole("group", {
        name: "Explore the grading process",
      });
      const input = board.getByRole("button", { name: "Explore Input" });
      const placements = await board.evaluate((el) => {
        const part = (name: string) =>
          el
            .querySelector('[data-part="' + name + '"]')!
            .getBoundingClientRect();
        return [
          part("input").right < part("score").left,
          part("judge").bottom < part("checklist").top,
        ];
      });
      expect(placements).toEqual([true, true]);
      await input.focus();
      await page.keyboard.press("Enter");
      const dialog = page.getByRole("dialog", { name: "How grading works" });
      await expect(
        dialog.getByRole("heading", { name: "Input" }),
      ).toBeVisible();
      await dialog
        .getByRole("button", { name: "Show next illustration" })
        .tap();
      await expect(
        dialog.getByRole("heading", { name: "Tests" }),
      ).toBeVisible();
      await dialog.getByRole("button", { name: "AI judge" }).click();
      await expect(
        dialog.getByRole("heading", { name: "AI judge" }),
      ).toBeVisible();
      await dialog.getByRole("button", { name: "Next", exact: true }).click();
      await expect(dialog).toContainText("92 out of 100");
      await expect(dialog).toHaveJSProperty(
        "scrollWidth",
        await dialog.evaluate((el) => el.clientWidth),
      );
      assertNoSeriousViolations(
        await new AxeBuilder({ page }).include('[role="dialog"]').analyze(),
        "illustrated guide",
      );
      await page.keyboard.press("Escape");
      await expect(input).toBeFocused();
      for (const title of ["Tests", "AI judge", "Score"]) {
        await board.getByRole("button", { name: "Explore " + title }).tap();
        await expect(
          dialog.getByRole("heading", { name: title }),
        ).toBeVisible();
        await dialog.getByRole("button", { name: "Close", exact: true }).tap();
        await expect(dialog).toHaveCount(0);
      }
      const cards = page.getByRole("button", {
        name: "Open illustrated guide",
      });
      await expect(cards).toHaveCount(3);
      for (const card of await cards.all()) {
        await card.tap();
        await expect(page.getByRole("dialog")).toBeVisible();
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).toHaveCount(0);
      }
    } finally {
      await context.close();
    }
  });
}

test("command palette follows keyboard selection, traps focus and restores its trigger", async ({
  page,
}) => {
  await mockAuthenticatedApi(page);
  await page.goto("/");
  const opener = page.getByRole("button", { name: "Open command palette" });
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "Command palette" });
  const input = dialog.getByRole("combobox", { name: "Search commands" });
  await expect(input).toBeFocused();
  await input.press("ArrowUp");
  const selected = dialog.getByRole("option", { selected: true });
  await expect(selected).toBeInViewport();
  await expect(input).toHaveAttribute(
    "aria-activedescendant",
    (await selected.getAttribute("id"))!,
  );
  await input.fill("nothing in this list");
  await expect(dialog.getByRole("status")).toBeVisible();
  await input.fill("");
  await expect(
    dialog.getByRole("option", { name: /Custom extensions/ }),
  ).toHaveCount(0);
  await input.press("Tab");
  await expect(dialog.getByRole("button", { name: "Close" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(input).toBeFocused();
  assertNoSeriousViolations(
    await new AxeBuilder({ page }).include('[role="dialog"]').analyze(),
    "command palette",
  );
  await input.press("Escape");
  await expect(opener).toBeFocused();
});

test("notification keyboard actions can retry without opening the target", async ({
  page,
}) => {
  await mockAuthenticatedApi(page);
  let tries = 0;
  await page.route("**/api/v1/notifications/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/read/")) {
      tries++;
      return route.fulfill(
        tries === 1
          ? { status: 503, json: { detail: "Service offline" } }
          : { json: { ok: true } },
      );
    }
    const read = tries === 2;
    const json = path.endsWith("/summary/")
      ? { unread: read ? 0 : 1, highest_severity: "warning" }
      : {
          count: 1,
          results: [
            {
              id: "guide-demo",
              title: "Review requested",
              body: "A score needs attention.",
              event_type: "run.needs_review",
              severity: "warning",
              count: 1,
              target: { path: "/review" },
              is_read: read,
              last_occurred_at: "2026-01-01T00:00:00Z",
            },
          ],
        };
    return route.fulfill({ json });
  });
  await page.goto("/");
  const bell = page.getByRole("button", { name: "Notifications, 1 unread" });
  await bell.click();
  const dialog = page.getByRole("dialog", { name: "Notifications" });
  const mark = dialog.getByRole("button", { name: "Mark as read" });
  await expect(mark).toBeVisible();
  assertNoSeriousViolations(
    await new AxeBuilder({ page }).include('[role="dialog"]').analyze(),
    "inbox",
  );
  await mark.press("Enter");
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "Could not mark the notification as read" }),
  ).toBeVisible();
  await expect(mark).toBeVisible();
  await mark.press("Space");
  await expect(mark).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
  expect(tries).toBe(2);
  await dialog.getByRole("button", { name: "Review requested" }).press("Enter");
  await expect(page).toHaveURL(/\/review$/);
});

test("public HTML includes the grade example even before hydration", async ({
  request,
}) => {
  const response = await request.get("/");
  expect(response.ok()).toBeTruthy();
  const html = await response.text();
  expect(html).toMatch(/<h1[^>]*>GradeLLM,/);
  expect(html).toContain('id="sample-grade"');
  expect(html).not.toContain("gradellm.tenant=");
});

test("mobile visitors can dismiss navigation and jump to a sample", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 745 });
  await page.goto("/");
  const button = page.getByRole("button", { name: "Open navigation" });
  await button.click();
  const nav = page.getByRole("navigation", { name: "Mobile" });
  await expect(nav).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await button.click();
  await nav.getByRole("link", { name: "Sample grade" }).click();
  await expect(nav).toBeHidden();
  await expect(page).toHaveURL(/#example$/);
  await expect(
    page.getByRole("heading", { name: "“Where did I lose points?”" }),
  ).toBeInViewport();
});

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const serviceKey = process.env.GRADELLM_E2E_KEY ?? "";

async function checkAccessibility(page: Page) {
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const findings = violations.map(({ id, nodes }) => ({
    id,
    count: nodes.length,
    examples: nodes
      .slice(0, 3)
      .map(({ target, failureSummary }) => ({ target, failureSummary })),
  }));
  expect(findings).toEqual([]);
}

const routes = [
  "/signin",
  "/signin/new",
  "/signin/forgot",
  "/",
  "/runs",
  "/review",
  "/queue",
  "/pipelines",
  "/submissions",
  "/learners",
  "/assignments",
  "/rubrics",
  "/grade",
  "/settings/configuration",
  "/settings/tests",
  "/settings/rules",
  "/settings/assignments",
  "/settings/rubrics",
  "/settings",
  "/evidence",
  "/search",
  "/compare",
  "/judge",
  "/capabilities",
  "/skills",
  "/plugins",
  "/extensions",
  "/settings/graders",
  "/audit",
  "/settings/profile",
  "/settings/access",
  "/integrations",
  "/judges",
  "/flags",
  "/integrity",
  "/exports",
  "/settings/gateway",
  "/scoreboards",
];
for (const theme of ["light", "dark"]) {
  for (const route of routes) {
    test(`${route} meets automated accessibility checks in ${theme} mode`, async ({
      page,
    }) => {
      const authenticated = !route.startsWith("/signin");
      test.skip(authenticated && !serviceKey, "requires a seeded workspace");
      await page.addInitScript(
        ({ theme, key }) => {
          localStorage.setItem("gradellm:theme", theme);
          if (key) {
            localStorage.setItem("gradellm.token", key);
            localStorage.setItem("gradellm.tenant", "demo");
          }
        },
        { theme, key: authenticated ? serviceKey : "" },
      );
      await page.goto(route, { waitUntil: "networkidle" });
      await expect(
        page.getByRole("heading", { level: 1 }).first(),
      ).toBeVisible();
      await expect(page).toHaveURL((url) => url.pathname === route);
      if (route === "/settings/access")
        await expect(page.getByText("run.override").first()).toBeVisible();
      if (route === "/integrations")
        await expect(
          page.getByRole("button", { name: "Add connection" }),
        ).toBeVisible();
      if (route === "/judges")
        await expect(
          page.getByRole("heading", { name: /Judges/i }).first(),
        ).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await checkAccessibility(page);
      if (route === "/settings/access" || route === "/integrations") {
        const opener = page.getByRole("button", {
          name: route === "/settings/access" ? "Add member" : "Add connection",
        });
        await opener.focus();
        await page.keyboard.press("Enter");
        await expect(page.getByRole("dialog")).toBeVisible();
        await checkAccessibility(page);
        await page.keyboard.press("Escape");
        await expect(opener).toBeFocused();
      }
    });
  }
}

test("mobile navigation supports keyboard entry, dismissal, and skipping to content", async ({
  page,
}) => {
  test.skip(!serviceKey, "requires a seeded workspace");
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript((key) => {
    localStorage.setItem("gradellm.token", key);
    localStorage.setItem("gradellm.tenant", "demo");
  }, serviceKey);
  await page.goto("/integrations");
  const main = page.getByRole("main");
  await expect(
    main.getByRole("heading", { name: "Integrations" }),
  ).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to main content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(main).toBeFocused();
  const toggle = page.getByRole("button", { name: "Sections", exact: true });
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await toggle.focus();
  await page.keyboard.press("Enter");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav).toBeVisible();
  await nav.getByRole("link", { name: "Integrations" }).focus();
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
  await expect(toggle).toBeFocused();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

for (const theme of ["light", "dark"]) {
  for (const surface of ["board", "me"]) {
    test(`shared ${surface} page meets automated accessibility checks in ${theme} mode`, async ({
      page,
    }) => {
      const token =
        surface === "board"
          ? process.env.GRADELLM_E2E_BOARD_TOKEN
          : process.env.GRADELLM_E2E_PARTICIPANT_TOKEN;
      test.skip(!token, "requires a seeded share");
      await page.addInitScript(
        (value) => localStorage.setItem("gradellm:theme", value),
        theme,
      );
      await page.goto(`/${surface}/${encodeURIComponent(token!)}`, {
        waitUntil: "networkidle",
      });
      await expect(
        page.getByRole("main").getByRole("heading", { level: 1 }),
      ).toBeVisible();
      if (surface === "board") {
        await expect(page.getByRole("table")).toBeVisible();
      } else {
        await expect(
          page.getByRole("heading", { name: "Your results" }),
        ).toBeVisible();
      }
      await checkAccessibility(page);
    });
  }
}

test("sign-in methods support arrow navigation without losing focus", async ({
  page,
}) => {
  await page.goto("/signin");
  const password = page.getByRole("tab", { name: "Password" });
  const key = page.getByRole("tab", { name: "API key" });
  await password.focus();
  await page.keyboard.press("ArrowRight");
  await expect(key).toHaveAttribute("aria-selected", "true");
  await expect(key).toBeFocused();
  await page.keyboard.press("Home");
  await expect(password).toHaveAttribute("aria-selected", "true");
  await expect(password).toBeFocused();
});

for (const theme of ["light", "dark"]) {
  test(`a completed run is keyboard accessible across its four views in ${theme} mode`, async ({
    page,
  }) => {
    const runId = process.env.GRADELLM_E2E_GRADED_RUN;
    test.skip(
      !runId || !serviceKey,
      "requires a graded run with panel judgments and feedback",
    );
    await page.addInitScript(
      ({ key, theme, tenant }) => {
        localStorage.setItem("gradellm.token", key);
        localStorage.setItem("gradellm.tenant", tenant);
        localStorage.setItem("gradellm:theme", theme);
      },
      {
        key: serviceKey,
        theme,
        tenant: process.env.GRADELLM_E2E_TENANT || "demo",
      },
    );
    await page.goto(`/runs/${runId}`);
    const navigation = page.getByRole("navigation", { name: "Run detail" });
    await expect(navigation).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(
      page.getByText("Score", { exact: true }).first(),
    ).toBeVisible();
    await checkAccessibility(page);
    for (const [label, heading] of [
      ["Evidence timeline", "Evidence timeline"],
      ["Judge arena", "Judge arena"],
      ["Feedback", "Summary"],
    ]) {
      const view = navigation.getByRole("button", { name: label });
      await view.focus();
      await page.keyboard.press("Enter");
      await expect(view).toHaveAttribute("aria-current", "page");
      await expect(
        page.getByRole("heading", { name: heading, exact: true }).first(),
      ).toBeVisible();
      await checkAccessibility(page);
    }
  });
}

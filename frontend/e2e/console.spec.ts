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

test.describe("authentication", () => {
  test("an unauthenticated visitor is sent to sign in, not to a wall of errors", async ({
    page,
  }) => {
    await page.goto("/runs");
    await expect(page).toHaveURL(/\/signin/);
    await expect(page.getByRole("heading", { name: /sign in/i })).toBeVisible();
  });

  test("a service-account key gets in", async ({ page }) => {
    await page.goto("/signin");
    await page.getByRole("tab", { name: /api key/i }).click();
    await page.getByLabel(/service-account key/i).fill(KEY);
    await page.getByRole("button", { name: /^sign in$/i }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  });

  test("a bad key is refused with a reason", async ({ page }) => {
    await page.goto("/signin");
    await page.getByRole("tab", { name: /api key/i }).click();
    await page.getByLabel(/service-account key/i).fill("glm_not_a_real_key");
    await page.getByRole("button", { name: /^sign in$/i }).click();

    await expect(
      page.getByRole("alert").filter({ hasText: /key|credential/i }),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/signin/);
  });
});

test.describe("the console renders real data", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the dashboard shows grades, not placeholders", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await expect(page.getByText(/grades? recorded across/i)).toBeVisible();
    const response = await page.request.get("/api/v1/review-queue/", {
      headers: { Authorization: `Bearer ${KEY}`, "X-Tenant": "demo" },
    });
    expect(response.ok()).toBe(true);
    const held = await response.json();
    expect(held.length).toBeGreaterThan(0);
    await expect(
      page.getByRole("link", {
        name: `Review queue ${held.length}`,
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.getByText(/^\d+%$/).first()).toBeVisible();
  });

  test("every chart can be read as a table", async ({ page }) => {
    await page.goto("/");
    const toggle = page.getByText("Show the numbers").first();
    await toggle.click();
    await expect(page.getByRole("table").first()).toBeVisible();
  });

  test("the runs list links through to a run", async ({ page }) => {
    await page.goto("/runs");
    await expect(page.getByRole("heading", { name: /runs/i })).toBeVisible();
    await page
      .getByRole("link")
      .filter({ hasText: /^[0-9a-f]{8}$/ })
      .first()
      .click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+/);
  });

  test("the evidence explorer filters to deterministic evidence", async ({
    page,
  }) => {
    await page.goto("/evidence");
    const select = page.getByRole("combobox", { name: "Run", exact: true });
    await expect(select.locator("option").first()).toBeAttached();
    const ids = await select
      .locator("option")
      .evaluateAll((options) =>
        options.map((option) => (option as HTMLOptionElement).value),
      );
    for (const id of ids) {
      const response = await page.request.get(`/api/v1/runs/${id}/timeline/`, {
        headers: { Authorization: `Bearer ${KEY}`, "X-Tenant": "demo" },
      });
      expect(response.ok()).toBeTruthy();
      const rows: Array<{
        is_deterministic: boolean;
        id: string;
        key: string;
        producer: string;
      }> = await response.json();
      const deterministic = rows.filter((row) => row.is_deterministic).length;
      if (!deterministic || deterministic === rows.length) continue;
      await select.selectOption(id);
      const heading = page.getByRole("heading", {
        name: /of \d+ observations/,
      });
      await expect(heading).toHaveText(
        `${rows.length} of ${rows.length} observations`,
      );
      await page.getByLabel(/deterministic only/i).check();
      await expect(heading).toHaveText(
        `${deterministic} of ${rows.length} observations`,
      );
      const finding = rows[0];
      await page.goto(`/evidence?run=${id}&observation=${finding.id}`);
      await expect(select).toHaveValue(id);
      await expect(heading).toHaveText(`1 of ${rows.length} observations`);
      const results = page.getByRole("list", { name: "Observations" });
      await expect(results.getByRole("listitem")).toHaveCount(1);
      await expect(results.locator("dl").first()).toContainText(finding.key);
      await expect(results.locator("dl").first()).toContainText(
        finding.producer,
      );
      await results.getByRole("button", { name: "Same source" }).click();
      const count = rows.filter(
        (row) => row.producer === finding.producer,
      ).length;
      await expect(heading).toHaveText(
        `${count} of ${rows.length} observations`,
      );
      await expect(page).not.toHaveURL(/observation=/);
      await page.getByRole("button", { name: "Clear filters" }).click();
      await expect(heading).toHaveText(
        `${rows.length} of ${rows.length} observations`,
      );
      return;
    }
    throw new Error(
      "The seeded tenant needs a run with both deterministic and judge evidence.",
    );
  });

  test("capabilities reports which judges can actually run", async ({
    page,
  }) => {
    await page.goto("/capabilities");
    await expect(
      page.getByRole("heading", { name: /capabilities/i }),
    ).toBeVisible();
    await expect(page.getByText(/heuristic/).first()).toBeVisible();
  });
});

test.describe("interface behaviour", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the command palette navigates", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await page.keyboard.press("ControlOrMeta+k");
    await expect(
      page.getByRole("dialog", { name: /command palette/i }),
    ).toBeVisible();

    await page.getByLabel(/search commands/i).fill("evidence");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/evidence/);
  });

  test("the theme choice survives a reload", async ({ page }) => {
    await page.addInitScript(() => {
      new MutationObserver(() => {
        if (document.querySelector(".workspace-shell #top"))
          document.documentElement.dataset.duplicateNavigation = "true";
      }).observe(document, { childList: true, subtree: true });
    });
    await page.goto("/");
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await expect(page.locator("[data-duplicate-navigation]")).toHaveCount(0);
    await page.getByRole("radio", { name: "Dark" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    await page.reload();
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await expect(page.locator("[data-duplicate-navigation]")).toHaveCount(0);
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  });

  test("the API is reached same-origin, with the slash Django needs", async ({
    page,
  }) => {
    const responses: { url: string; status: number }[] = [];
    page.on("response", (response) => {
      if (response.url().includes("/api/v1/")) {
        responses.push({ url: response.url(), status: response.status() });
      }
    });

    const analytics = page.waitForResponse(
      (response) => new URL(response.url()).pathname === "/api/v1/analytics/",
    );
    await page.goto("/");
    await analytics;
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

    expect(responses.length).toBeGreaterThan(0);
    for (const response of responses) {
      expect(
        response.status,
        `${response.url} returned ${response.status}`,
      ).toBeLessThan(400);
      const url = new URL(response.url);
      expect(url.origin).toBe(new URL(page.url()).origin);
      expect(url.pathname.endsWith("/")).toBe(true);
    }
  });
});

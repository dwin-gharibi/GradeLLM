import { expect, test, type Page } from "@playwright/test";

const KEY = process.env.GRADELLM_E2E_KEY ?? "";

test.skip(!KEY, "set GRADELLM_E2E_KEY to a service-account key to run these");
test.describe.configure({ mode: "serial" });

async function signIn(page: Page) {
  await page.goto("/signin");
  await page.evaluate((key) => {
    localStorage.setItem("gradellm.token", key);
    localStorage.setItem("gradellm.tenant", "demo");
  }, KEY);
}

function unique(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}`;
}

async function openAccess(page: Page) {
  await page.goto("/settings/access");
  await expect(page.getByRole("heading", { name: "Access" })).toBeVisible();
}

test.describe("the sign-in screen", () => {
  test("has no console chrome on it", async ({ page }) => {
    await page.goto("/signin");

    await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  });

  test("states what the product does beside the form", async ({ page }) => {
    await page.goto("/signin");

    await expect(
      page.getByRole("heading", { name: /why 92 out of 100/i }),
    ).toBeVisible();
  });
});

test.describe("members", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the role table is read from the API rather than written here", async ({
    page,
  }) => {
    await openAccess(page);

    const table = page.locator("table");
    await expect(table).toContainText("Owner");
    await expect(table).toContainText("run.override");
  });

  test("filters role permissions by action or ID on a narrow screen", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 740 });
    await openAccess(page);
    const roles = page.getByLabel("Filter permissions by role");
    const search = page.getByLabel("Find a permission");
    const table = page.locator("table");
    await expect(
      table.getByText("run.override", { exact: true }),
    ).toBeVisible();
    await roles.selectOption("grader");
    await search.fill("release grades");
    await expect(table.locator("tbody tr")).toHaveCount(1);
    await expect(table.locator("tbody")).toContainText("run.override");
    await expect(
      table.locator("tbody").getByText("Grader", { exact: true }),
    ).toBeVisible();
    await search.fill("run.override");
    await roles.selectOption("viewer");
    await expect(page.getByText(/No permissions match/)).toBeVisible();
    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(table.getByText("Start grading runs")).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
  });

  test("a member can be added and removed", async ({ page }) => {
    const email = `${unique("marker")}@example.edu`;
    await openAccess(page);

    await page.getByRole("button", { name: "Add member" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByLabel("Role").selectOption("grader");
    await dialog.getByRole("button", { name: "Add" }).click();
    await expect(dialog).toBeHidden();

    const row = page.locator("li", { hasText: email }).first();
    await expect(row).toBeVisible();
    await expect(row).toContainText("grader");

    await row.getByRole("button", { name: `Actions for ${email}` }).click();
    await page.getByRole("menuitem", { name: "Remove from tenant…" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Remove" })
      .click();

    await page.reload();
    await expect(page.getByText(email)).toHaveCount(0);
  });

  test("a role change survives a reload", async ({ page }) => {
    const email = `${unique("promoted")}@example.edu`;
    await openAccess(page);

    await page.getByRole("button", { name: "Add member" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByLabel("Role").selectOption("viewer");
    await dialog.getByRole("button", { name: "Add" }).click();
    await expect(dialog).toBeHidden();

    const row = page.locator("li", { hasText: email }).first();
    await row.getByRole("button", { name: `Actions for ${email}` }).click();
    await page.getByRole("menuitem", { name: "Make instructor" }).click();

    await page.reload();
    await expect(page.locator("li", { hasText: email }).first()).toContainText(
      "instructor",
    );

    const again = page.locator("li", { hasText: email }).first();
    await again.getByRole("button", { name: `Actions for ${email}` }).click();
    await page.getByRole("menuitem", { name: "Remove from tenant…" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Remove" }).click();
  });

  test("the role picker says what each role permits", async ({ page }) => {
    await openAccess(page);
    await page.getByRole("button", { name: "Add member" }).click();

    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Role").selectOption("grader");
    await expect(dialog).toContainText("run.override");

    await dialog.getByLabel("Role").selectOption("owner");
    await expect(dialog).toContainText(/Everything/i);

    await dialog.getByRole("button", { name: "Cancel" }).click();
  });
});

test.describe("keys", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("a new key shows its secret once and says so", async ({ page }) => {
    const name = unique("e2e key");
    await openAccess(page);

    await page.getByRole("button", { name: "Issue key" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByRole("button", { name: "Issue" }).click();

    const secret = page.getByRole("dialog").locator("code");
    await expect(secret).toContainText("glm_");
    await expect(page.getByRole("dialog")).toContainText(/only time/i);

    const value = (await secret.textContent()) ?? "";
    await page.getByRole("button", { name: "I have copied it" }).click();

    await page.reload();
    await expect(page.getByText(value, { exact: true })).toHaveCount(0);
    await expect(page.locator("li", { hasText: name }).first()).toBeVisible();
  });

  test("revoked keys are hidden until asked for", async ({ page, request }) => {
    const name = unique("retired");
    const headers = { Authorization: `Bearer ${KEY}`, "X-Tenant": "demo" };
    const issued = await request.post("/api/v1/api-keys/", {
      headers,
      data: { name, scopes: ["run.read"] },
    });
    expect(issued.status()).toBe(201);
    const { key } = await issued.json();
    expect(
      (await request.delete(`/api/v1/api-keys/${key.id}/`, { headers })).ok(),
    ).toBe(true);
    await openAccess(page);

    const toggle = page.getByRole("button", { name: /revoked/ });
    await expect(toggle).toBeVisible();
    const retiredKey = page.getByRole("button", {
      name: `Actions for ${name}`,
      exact: true,
    });
    await expect(retiredKey).toHaveCount(0);

    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-pressed", "true");
    await expect(retiredKey).toBeVisible();
  });

  test("rotating a key issues a new secret and keeps the record", async ({
    page,
  }) => {
    const name = unique("rotate me");
    await openAccess(page);

    await page.getByRole("button", { name: "Issue key" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByRole("button", { name: "Issue" }).click();
    const first =
      (await page.getByRole("dialog").locator("code").textContent()) ?? "";
    await page.getByRole("button", { name: "I have copied it" }).click();

    const row = page.locator("li", { hasText: name }).first();
    await row.getByRole("button", { name: `Actions for ${name}` }).click();
    await page.getByRole("menuitem", { name: "Rotate secret…" }).click();

    dialog = page.getByRole("dialog");
    const second = (await dialog.locator("code").textContent()) ?? "";
    expect(second).not.toEqual(first);
    await expect(dialog).toContainText(/previous secret stopped working/i);
    await page.getByRole("button", { name: "I have copied it" }).click();

    await page.reload();
    await expect(page.locator("li", { hasText: name }).first()).toBeVisible();
  });

  test("revoking says what will break before it happens", async ({ page }) => {
    const name = unique("revoke me");
    await openAccess(page);

    await page.getByRole("button", { name: "Issue key" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByRole("button", { name: "Issue" }).click();
    await page.getByRole("button", { name: "I have copied it" }).click();

    const row = page.locator("li", { hasText: name }).first();
    await row.getByRole("button", { name: `Actions for ${name}` }).click();
    await page.getByRole("menuitem", { name: "Revoke…" }).click();

    const confirm = page.getByRole("dialog");
    await expect(confirm).toContainText(/stops working at once/i);
    await expect(confirm).toContainText(/audit trail/i);
    await confirm.getByRole("button", { name: "Revoke key" }).click();

    await page.reload();
    await expect(page.locator("li", { hasText: name })).toHaveCount(0);
    await page.getByRole("button", { name: /revoked/ }).click();
    await expect(page.locator("li", { hasText: name }).first()).toContainText(
      "revoked",
    );
  });
});

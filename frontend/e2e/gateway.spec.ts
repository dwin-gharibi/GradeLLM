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

test.beforeEach(async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/gateway");
  await expect(
    page.getByRole("heading", { name: "Model gateway" }),
  ).toBeVisible();
});

test("every deployment reports whether it can actually serve a panel", async ({
  page,
}) => {
  await page.getByRole("button", { name: "Models", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Model deployments" }),
  ).toBeVisible();
  const models = page
    .locator("details")
    .filter({ has: page.getByText("Missing credential", { exact: true }) });
  await expect(models.first()).toBeVisible();
  const filter = page.getByLabel("Deployment status");
  await filter.selectOption("missing");
  await expect(page.locator("summary").first()).toContainText(
    "Missing credential",
  );
  const groups = page
    .locator("details")
    .filter({ has: page.getByText("Missing credential", { exact: true }) });
  const count = await groups.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) {
    const group = groups.nth(i);
    if ((await group.getAttribute("open")) === null)
      await group.locator("summary").first().click();
    await expect(
      group.getByRole("button", { name: "View calls" }).first(),
    ).toBeVisible();
  }
  await filter.selectOption("ready");
  await expect(models).toHaveCount(0);
});

test("spend is broken down by model group and comes from the ledger", async ({
  page,
}) => {
  await expect(
    page.getByText("Total spend", { exact: true }).locator(".."),
  ).toContainText(/\$[\d,]+\.\d{2,6}/);
  await expect(page.getByText("By model group", { exact: true })).toBeVisible();
});

test("the ledger is hidden until asked for, then shows one row per call", async ({
  page,
}) => {
  const ledger = page.getByRole("table", { name: "Model calls" });
  await expect(ledger).toHaveCount(0);
  await page.getByRole("button", { name: "Ledger", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Call history" }),
  ).toBeVisible();
  const rows = ledger.locator("tbody tr");
  const empty = page.getByText("No model calls recorded yet");
  await expect(rows.first().or(empty).first()).toBeVisible();
});

test("a key is created with its limits, shows its secret once, and can be revoked", async ({
  page,
}) => {
  const name = `e2e-${Date.now()}`;

  await page.getByRole("button", { name: "New key" }).click();
  const dialog = page.getByRole("dialog", { name: "New key" });
  await expect(dialog).toBeVisible();

  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Team").fill("End-to-end tests");
  await dialog.getByLabel("Budget (USD)").fill("1.50");
  await dialog.getByLabel("Requests per minute").fill("30");
  await dialog.getByRole("button", { name: "Create" }).click();

  const secret = page.getByRole("dialog", {
    name: new RegExp(`${name} — copy this now`),
  });
  await expect(secret).toBeVisible({ timeout: 15_000 });
  await expect(secret.locator("code")).toContainText(/glm_|sk-/);
  await secret.getByRole("button", { name: "I have copied it" }).click();

  await page.reload();
  const row = page
    .locator("li")
    .filter({ has: page.getByRole("button", { name: `Actions for ${name}` }) });
  await expect(row).toBeVisible({ timeout: 15_000 });
  await expect(row).toContainText("of $1.50");
  await expect(row).toContainText("30 rpm");
  await expect(row).toContainText("End-to-end tests");

  await row.getByRole("button", { name: `Actions for ${name}` }).click();
  await page.getByRole("menuitem", { name: /Revoke|Delete/ }).click();
  const confirm = page.getByRole("dialog", {
    name: new RegExp(`Revoke ${name}`),
  });
  const button = confirm.getByRole("button", { name: "Revoke" });
  await expect(button).toBeDisabled();
  await confirm.getByRole("textbox").fill(name);
  await expect(button).toBeEnabled();
  await button.click();

  await expect(page.getByText(`${name} revoked.`)).toBeVisible({
    timeout: 15_000,
  });

  await page.reload();
  await expect(
    page
      .locator("li")
      .filter({
        has: page.getByRole("button", { name: `Actions for ${name}` }),
      })
      .getByText("revoked"),
  ).toBeVisible({ timeout: 15_000 });
});

test("the forecast says how little it is based on rather than inventing a number", async ({
  page,
}) => {
  const tile = page.getByText("Projected spend", { exact: true }).locator("..");
  await expect(tile).toBeVisible();
  await expect(tile).toContainText(/\$|—/);
  await page.getByText("How the projection works").click();
  await expect(page.locator("details[open] p").first()).not.toHaveText("");
});

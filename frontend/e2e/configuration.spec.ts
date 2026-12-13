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

const FIELD = "quotas.runs_per_minute";

async function openQuotas(page: Page) {
  await page.goto("/settings/configuration");
  await expect(
    page.getByRole("heading", { name: "Configuration" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Quotas", exact: true }).click();
  return page.locator(`text=${FIELD}`).locator("..").locator("..");
}

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

test("every value says which layer set it", async ({ page }) => {
  await openQuotas(page);
  await expect(page.getByText("deployment default").first()).toBeVisible();
});

test("a change is checked against the whole document before it can be saved", async ({
  page,
}) => {
  const field = await openQuotas(page);
  const current = await field.getByRole("spinbutton").inputValue();
  await field.getByRole("spinbutton").fill(String(Number(current) + 5));

  const bar = page.locator("text=/[0-9]+ changes?/").first().locator("..");
  await expect(bar).toBeVisible();

  const save = bar.getByRole("button", { name: "Save" });
  await expect(save).toBeDisabled();

  await bar.getByRole("button", { name: "Check" }).click();
  await expect(
    page.getByRole("status").or(page.getByRole("alert")).first(),
  ).toBeVisible();
});

test("a refusal names the section that actually holds the problem", async ({
  page,
}) => {
  const field = await openQuotas(page);
  const current = await field.getByRole("spinbutton").inputValue();
  await field.getByRole("spinbutton").fill(String(Number(current) + 3));
  const bar = page.locator("text=/[0-9]+ changes?/").first().locator("..");
  await bar.getByRole("textbox").fill("End-to-end test, expecting a refusal");
  await bar.getByRole("button", { name: "Save" }).click();

  const refusal = page.getByText("This change was refused");
  const accepted = page.getByText(/A new version was recorded/);
  await expect(refusal.or(accepted).first()).toBeVisible({ timeout: 15_000 });

  if (await refusal.isVisible()) {
    const link = page.getByRole("button", { name: /^sandbox\./ });
    await expect(link).toBeVisible();
    await link.click();
    await expect(page.getByText("sandbox.provider").first()).toBeVisible();

    await page.getByRole("checkbox", { name: /allow unisolated/ }).check();
    const bar2 = page.locator("text=/[0-9]+ changes?/").first().locator("..");
    await bar2
      .getByRole("textbox")
      .fill("Accepting the unisolated sandbox for the demo");
    await bar2.getByRole("button", { name: "Save" }).click();
    await expect(accepted).toBeVisible({ timeout: 15_000 });
  }
});

test("a saved change survives a reload and is attributed", async ({ page }) => {
  const field = await openQuotas(page);
  const current = await field.getByRole("spinbutton").inputValue();
  const target = String(Number(current) + 7);
  await field.getByRole("spinbutton").fill(target);

  const bar = page.locator("text=/[0-9]+ changes?/").first().locator("..");
  await bar.getByRole("textbox").fill("End-to-end test raising the run rate");
  await bar.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText(/A new version was recorded/)).toBeVisible({
    timeout: 15_000,
  });

  await page.reload();
  await page.getByRole("button", { name: "Quotas", exact: true }).click();
  const after = page.locator(`text=${FIELD}`).locator("..").locator("..");
  await expect(after.getByRole("spinbutton")).toHaveValue(target);
  await expect(after.getByText("set here")).toBeVisible();
});

test("the history records who and why, and a rollback puts the value back", async ({
  page,
}) => {
  const field = await openQuotas(page);
  const before = await field.getByRole("spinbutton").inputValue();

  await page.getByRole("button", { name: "History" }).click();
  const sheet = page.getByRole("dialog", { name: "Configuration history" });
  await expect(sheet).toBeVisible();
  await expect(
    sheet.getByText("End-to-end test raising the run rate").first(),
  ).toBeVisible({
    timeout: 15_000,
  });
  await expect(sheet.getByText("current").first()).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Quotas", exact: true }).click();
  const changed = String(Number(before) + 11);
  await page
    .locator(`text=${FIELD}`)
    .locator("..")
    .locator("..")
    .getByRole("spinbutton")
    .fill(changed);
  const bar = page.locator("text=/[0-9]+ changes?/").first().locator("..");
  await bar.getByRole("textbox").fill("End-to-end test, a change to roll back");
  await bar.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/A new version was recorded/)).toBeVisible({
    timeout: 15_000,
  });

  await page.reload();
  await page.getByRole("button", { name: "Quotas", exact: true }).click();
  await expect(
    page
      .locator(`text=${FIELD}`)
      .locator("..")
      .locator("..")
      .getByRole("spinbutton"),
  ).toHaveValue(changed);

  await page.getByRole("button", { name: "History" }).click();
  await sheet.getByRole("button", { name: "Restore" }).first().click();
  await expect(
    page.getByRole("status").filter({ hasText: /Restored version/ }),
  ).toBeVisible({ timeout: 15_000 });

  await page.reload();
  await page.getByRole("button", { name: "Quotas", exact: true }).click();
  await expect(
    page
      .locator(`text=${FIELD}`)
      .locator("..")
      .locator("..")
      .getByRole("spinbutton"),
  ).toHaveValue(before);
});

test("a feature flag can be turned off and stays off", async ({ page }) => {
  await page.goto("/settings/configuration");
  const flag = page.getByRole("switch", { name: "governance.auto-release" });
  await expect(flag).toBeVisible();

  const before = await flag.getAttribute("aria-checked");
  await flag.click();
  await expect(page.getByText(/is now (on|off)/)).toBeVisible({
    timeout: 15_000,
  });

  await page.reload();
  const after = page.getByRole("switch", { name: "governance.auto-release" });
  await expect(after).not.toHaveAttribute("aria-checked", before ?? "true");

  await after.click();
  await expect(page.getByText(/is now (on|off)/)).toBeVisible({
    timeout: 15_000,
  });
});

test("the configuration exports as YAML the way it says it does", async ({
  page,
}) => {
  await page.goto("/settings/configuration");
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: 30_000 }),
    page.getByRole("button", { name: "Export" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.yaml$/);

  const stream = await download.createReadStream();
  const body: Buffer = await new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    stream.on("data", (chunk: Buffer) => chunks.push(chunk));
    stream.on("end", () => resolve(Buffer.concat(chunks)));
    stream.on("error", reject);
  });
  expect(body.toString()).toContain("quotas");
});

test("one assignment can override and then inherit the grading seed", async ({
  page,
  request,
}) => {
  const slug = "config-" + Date.now();
  const headers = { Authorization: `Bearer ${KEY}`, "X-Tenant": "demo" };
  const response = await request.post("/api/v1/assignments/", {
    headers,
    data: { slug, title: "Configuration test" },
  });
  expect(response.ok()).toBeTruthy();
  await page.goto("/settings/configuration");
  const open = async () => {
    await page.getByLabel("Apply settings to").selectOption(slug);
    await expect(
      page.getByText(/Edits apply to this assignment/),
    ).toBeVisible();
    await page.getByPlaceholder("Search across sections").fill("grading.seed");
  };
  await open();
  const seed = page.getByRole("spinbutton", { name: "seed", exact: true });
  const original = await seed.inputValue();
  const target = String(Number(original) + 1);
  const save = async () => {
    const bar = page.locator("text=/[0-9]+ changes?/").first().locator("..");
    await bar.getByRole("textbox").fill("Test assignment inheritance");
    const saved = page.waitForResponse(
      (r) =>
        r.url().includes("/assignments/" + slug + "/") &&
        r.request().method() === "PUT",
    );
    await bar.getByRole("button", { name: "Save" }).click();
    expect((await saved).ok()).toBeTruthy();
    await page.reload();
    await open();
  };
  await seed.fill(target);
  await save();
  await expect(seed).toHaveValue(target);
  await page
    .getByRole("button", { name: "Use the inherited value instead" })
    .click();
  await save();
  await expect(seed).toHaveValue(original);
});

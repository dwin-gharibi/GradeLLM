import { expect, test } from "@playwright/test";

test("switching organisations replaces data and available integration actions in every tab", async ({ page, context }) => {
  const username = process.env.GRADELLM_E2E_ORG_USER;
  const password = process.env.GRADELLM_E2E_ORG_PASSWORD;
  const ownerOrg = process.env.GRADELLM_E2E_OWNER_ORG;
  const readerOrg = process.env.GRADELLM_E2E_READER_ORG;
  test.skip(!username || !password || !ownerOrg || !readerOrg, "requires one user in two seeded organisations");
  await page.goto("/signin?next=/integrations");
  await page.getByLabel("Username").fill(username!);
  await page.getByLabel("Password", { exact: true }).and(page.locator("input")).fill(password!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: new RegExp(ownerOrg!) }).click();
  const label = (org: string) => `Course connection for ${org}`;
  await expect(page.getByRole("heading", { name: new RegExp(label(ownerOrg!)) })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add connection" })).toBeVisible();
  const settings = await context.newPage();
  await settings.goto("/settings");
  await settings.getByLabel("Active tenant").selectOption(readerOrg!);
  await expect(page.getByRole("heading", { name: new RegExp(label(readerOrg!)) })).toBeVisible();
  await expect(page.getByRole("heading", { name: new RegExp(label(ownerOrg!)) })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add connection" })).toHaveCount(0);
  await settings.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/signin/);
  await expect(page.getByRole("heading", { name: new RegExp(label(readerOrg!)) })).toHaveCount(0);
});

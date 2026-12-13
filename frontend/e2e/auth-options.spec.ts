import { expect, test, type Page } from "@playwright/test";

import type { AuthOptions } from "../src/lib/auth-options";

const endpoint = "**/api/auth/options/";
const paused: AuthOptions = {
  registration: false,
  password_login: false,
  password_reset: false,
  key_login: false,
};

async function setOptions(page: Page, enabled: Partial<AuthOptions>) {
  await page.route(endpoint, (route) =>
    route.fulfill({ json: { ...paused, ...enabled } }),
  );
}

test("password-only sign-in hides disabled workspace and recovery links", async ({
  page,
}) => {
  await setOptions(page, { password_login: true });
  await page.goto("/signin");
  await expect(page.getByLabel("Username")).toBeVisible();
  await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
  await expect(page.getByRole("tablist")).toHaveCount(0);
  await expect(page.getByRole("tabpanel")).toHaveCount(0);
  await expect(page.locator('a[href="/signin/new"]')).toHaveCount(0);
  await expect(page.locator('a[href="/signin/forgot"]')).toHaveCount(0);
});

test("key-only sign-in opens the key field directly", async ({ page }) => {
  await setOptions(page, { key_login: true });
  await page.goto("/signin");
  await expect(page.getByLabel("Service-account key")).toBeVisible();
  await expect(page.getByRole("tablist")).toHaveCount(0);
  await expect(page.getByLabel("Username")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
});

for (const [path, heading] of [
  ["new", "Registration is closed"],
  ["forgot", "Password resets are disabled"],
  ["reset?uid=test&token=example", "Password resets are disabled"],
]) {
  test(`disabled /signin/${path} offers the available sign-in method`, async ({
    page,
  }) => {
    await setOptions(page, { key_login: true });
    await page.goto(`/signin/${path}`);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    await expect(page.locator("form")).toHaveCount(0);
    await page.getByRole("link", { name: "Back to sign in" }).click();
    await expect(page.getByLabel("Service-account key")).toBeVisible();
  });
}

test("paused sign-in leaves existing sessions intact and checks options anonymously", async ({
  page,
}) => {
  await page.addInitScript(() => {
    localStorage.setItem("gradellm.token", "existing-session");
    localStorage.setItem("gradellm.tenant", "existing-workspace");
    document.cookie = "test_cookie=private; path=/";
  });
  await setOptions(page, {});
  const request = page.waitForRequest(endpoint);
  await page.goto("/signin");
  const headers = await (await request).allHeaders();
  expect(headers).not.toHaveProperty("cookie");
  expect(headers).not.toHaveProperty("authorization");
  expect(headers).not.toHaveProperty("x-tenant");
  await expect(
    page.getByRole("heading", { name: "Sign-in is paused" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open workspace" }),
  ).toHaveAttribute("href", "/");
  await expect(page.locator("form")).toHaveCount(0);
  expect(
    await page.evaluate(() => localStorage.getItem("gradellm.token")),
  ).toBe("existing-session");
  expect(
    await page.evaluate(() => localStorage.getItem("gradellm.tenant")),
  ).toBe("existing-workspace");
});

test("an options outage offers a retry without exposing disabled controls", async ({
  page,
}) => {
  let online = false;
  await page.route(endpoint, (route) =>
    online
      ? route.fulfill({
          json: { ...paused, password_login: true, password_reset: true },
        })
      : route.abort("failed"),
  );
  await page.goto("/signin/forgot");
  await expect(
    page.getByRole("alert").filter({ hasText: "Check your connection" }),
  ).toContainText("Check your connection");
  await expect(page.locator("form")).toHaveCount(0);
  online = true;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByLabel("Email")).toBeVisible();
});

test("public pages respect paused sign-in and registration", async ({
  page,
}) => {
  await page.route("**/api/auth/options/", (route) =>
    route.fulfill({
      json: {
        registration: false,
        password_login: false,
        key_login: false,
        password_reset: false,
      },
    }),
  );
  await page.goto("/");
  await expect(
    page.getByRole("link", { name: "Try the tutorial" }),
  ).toBeVisible();
  await expect(page.locator('a[href^="/signin"]')).toHaveCount(0);
  await page.getByRole("link", { name: "Try the tutorial" }).click();
  await expect(page).toHaveURL(/\/docs\/first-grade$/);
  await expect(page.locator('header a[href="/signin"]')).toHaveCount(0);
});

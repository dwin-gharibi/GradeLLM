import { expect, test, type Page } from "@playwright/test";

function unique(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}`;
}

test.describe("the way in", () => {
  test("sign in offers both doors and neither leaks the console", async ({
    page,
  }) => {
    await page.goto("/signin");

    await expect(page.getByRole("tab", { name: "Password" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "API key" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
  });

  test("every unauthenticated page reaches the others", async ({ page }) => {
    await page.goto("/signin");
    await page.getByRole("link", { name: "Create a workspace" }).click();
    await expect(page).toHaveURL(/\/signin\/new/);

    await page.getByRole("link", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/signin$/);

    await page.getByRole("link", { name: /Forgotten your password/i }).click();
    await expect(page).toHaveURL(/\/signin\/forgot/);

    await page.getByRole("link", { name: "Back to sign in" }).click();
    await expect(page).toHaveURL(/\/signin$/);
  });

  test("a bad password is refused with the server's reason", async ({
    page,
  }) => {
    await page.goto("/signin");
    await page.getByLabel("Username").fill("nobody");
    await page
      .getByLabel("Password", { exact: true })
      .and(page.locator("input"))
      .fill("definitely-not-it");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(
      page.getByRole("alert").filter({ hasText: /credential|accepted/i }),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/signin$/);
  });
});

test.describe("creating a workspace", () => {
  async function limited(page: Page): Promise<boolean> {
    return page.evaluate(async () => {
      const response = await fetch("/api/auth/signup/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: "", password: "", organisation: "" }),
      });
      return response.status === 429;
    });
  }

  test("the address is previewed as the organisation is typed", async ({
    page,
  }) => {
    await page.goto("/signin/new");
    await page
      .getByLabel("Organisation")
      .fill("Sharif University of Technology");

    await expect(
      page.getByText("sharif-university-of-technology"),
    ).toBeVisible();
  });

  test("a weak password is refused in the server's own words", async ({
    page,
  }) => {
    await page.goto("/signin/new");
    test.skip(await limited(page), "sign-up is rate limited right now");
    await page.getByLabel("Organisation").fill(unique("Weak Org"));
    await page.getByLabel("Email").fill(`${unique("weak")}@example.edu`);
    await page.getByLabel("Password").fill("password1234");
    await page.getByRole("button", { name: "Create workspace" }).click();

    await expect(page.getByRole("alert").first()).toContainText(
      /common|password/i,
    );
    await expect(page).toHaveURL(/\/signin\/new/);
  });

  test("signing up creates a workspace and lands in the console", async ({
    page,
  }) => {
    const name = unique("E2E College");
    await page.goto("/signin/new");
    test.skip(await limited(page), "sign-up is rate limited right now");
    await page.getByLabel("Organisation").fill(name);
    await page.getByLabel("Email").fill(`${unique("head")}@example.edu`);
    await page.getByLabel("Password").fill("correct-horse-battery-staple-42");
    await page.getByRole("button", { name: "Create workspace" }).click();

    await expect(page).toHaveURL(/\/$/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

    await page.goto("/settings/access");
    await expect(page.getByRole("heading", { name: "Access" })).toBeVisible();
    await expect(
      page.locator("li").filter({ hasText: "owner" }).first(),
    ).toBeVisible();
  });
});

test.describe("forgetting a password", () => {
  async function limited(page: Page): Promise<boolean> {
    return page.evaluate(async () => {
      const response = await fetch("/api/auth/password/reset/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: "probe@nowhere.test" }),
      });
      return response.status === 429;
    });
  }

  test("the confirmation does not say whether the address is known", async ({
    page,
  }) => {
    await page.goto("/signin/forgot");
    test.skip(
      await limited(page),
      "the reset endpoint is rate limited right now",
    );

    await page.getByLabel("Email").fill("definitely-nobody@nowhere.test");
    await page.getByRole("button", { name: "Send reset link" }).click();

    const notice = page.getByRole("status");
    await expect(notice).toContainText(/if an account exists/i);
    await expect(page.getByText(/check your spam folder/i)).toBeVisible();
  });

  test("an incomplete reset link explains itself", async ({ page }) => {
    await page.goto("/signin/reset");

    await expect(
      page.getByRole("heading", { name: /link is incomplete/i }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: /Ask for a new link/i }),
    ).toBeVisible();
  });

  test("a reset form will not submit two different passwords", async ({
    page,
  }) => {
    await page.goto("/signin/reset?uid=abc&token=def");
    await page.getByLabel("New password").fill("a-long-enough-password-1");
    await page.getByLabel("Repeat it").fill("a-different-one-entirely-2");

    await expect(page.getByText("Those do not match.")).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Set password/i }),
    ).toBeDisabled();
  });

  test("a forged token is refused by the server, not by the form", async ({
    page,
  }) => {
    await page.goto("/signin/reset?uid=MQ&token=not-a-real-token");
    test.skip(
      await limited(page),
      "the reset endpoint is rate limited right now",
    );

    const strong = "correct-horse-battery-staple-42";
    await page.getByLabel("New password").fill(strong);
    await page.getByLabel("Repeat it").fill(strong);
    await page.getByRole("button", { name: /Set password/i }).click();

    await expect(
      page.getByRole("alert").filter({ hasText: /expired|not valid|already/i }),
    ).toBeVisible();
  });
});

test.describe("the audit trail", () => {
  const KEY = process.env.GRADELLM_E2E_KEY ?? "";

  test.skip(!KEY, "needs a service-account key");

  async function signIn(page: Page) {
    await page.goto("/signin");
    await page.evaluate((key) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", "demo");
    }, KEY);
  }

  test("it shows what actually happened, newest first", async ({ page }) => {
    await signIn(page);
    await page.goto("/audit");

    await expect(page.getByRole("heading", { name: /Audit/ })).toBeVisible();
    await expect(page.locator("ol li button").first()).toBeVisible();
    await expect(page.locator("ol li").first()).toContainText(/\w+\.\w+/);
  });

  test("an entry opens onto what was recorded", async ({ page }) => {
    await signIn(page);
    await page.goto("/audit");
    await page.locator("ol li button").first().click();

    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog.locator("pre")).toBeVisible();
    await expect(dialog).toContainText(/Their secret values stay hidden/i);
  });

  test("the action filter is built from what is in the log", async ({
    page,
  }) => {
    await signIn(page);
    await page.goto("/audit");

    const select = page.getByLabel("Action");
    await expect(select.locator("option").nth(1)).toHaveText(/\(\d+\)\s*$/);

    await select.selectOption({ index: 1 });
    await expect(page.getByRole("button", { name: "Clear" })).toBeVisible();
  });
});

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

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

async function openFinishedRunActions(page: Page) {
  await page.goto("/runs");
  await page
    .getByRole("row")
    .or(page.getByRole("list", { name: "Grading runs" }).getByRole("listitem"))
    .filter({ has: page.getByText(/^(completed|needs review)$/i) })
    .getByRole("button", { name: "Run actions", exact: true })
    .first()
    .click();
}

test.describe("run actions", () => {
  test("the menu opens and every item says what it does", async ({ page }) => {
    await page.goto("/runs");
    await page.getByRole("button", { name: "Run actions" }).first().click();

    const menu = page.getByRole("menu", { name: "Run actions" });
    await expect(menu).toBeVisible();
    for (const label of ["Requeue", "Re-judge", "Cancel", "Export…"]) {
      await expect(
        menu.getByRole("menuitem", { name: new RegExp(label, "i") }),
      ).toBeVisible();
    }
  });

  test("an unavailable action explains itself rather than just greying out", async ({
    page,
  }) => {
    await openFinishedRunActions(page);
    await expect(page.getByText("This run already finished.")).toBeVisible();
  });

  test("requeue asks before doing anything, and states the cost", async ({
    page,
  }) => {
    await openFinishedRunActions(page);
    await page.getByRole("menuitem", { name: /Requeue/ }).click();

    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByText(/will spend|could not be estimated|Working out/),
    ).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
  });

  test("Escape closes a dialog and the page is scrollable again", async ({
    page,
  }) => {
    await page.goto("/runs");
    await page.getByRole("button", { name: "Run actions" }).first().click();
    await page.getByRole("menuitem", { name: /Export/ }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(page.locator("body")).toHaveCSS("overflow", "hidden");

    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.locator("body")).not.toHaveCSS("overflow", "hidden");
  });
});

test.describe("exports", () => {
  test("a report really downloads through the browser", async ({ page }) => {
    await page.goto("/runs");
    await page.getByRole("button", { name: "Run actions" }).first().click();
    await page.getByRole("menuitem", { name: /Export/ }).click();

    const dialog = page.getByRole("dialog");
    const pdf = dialog.getByRole("button", { name: /\.pdf/ }).first();
    await expect(pdf).toBeVisible({ timeout: 15_000 });
    await expect(pdf).toBeEnabled();

    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 30_000 }),
      pdf.click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/\.pdf$/);
    const stream = await download.createReadStream();
    const head: Buffer = await new Promise((resolve, reject) => {
      const chunks: Buffer[] = [];
      stream.on("data", (chunk: Buffer) => chunks.push(chunk));
      stream.on("end", () => resolve(Buffer.concat(chunks)));
      stream.on("error", reject);
    });
    expect(head.subarray(0, 5).toString()).toBe("%PDF-");
  });
});

test.describe("bulk actions", () => {
  test("selecting rows offers a batch, and the batch names its consequence", async ({
    page,
  }) => {
    await page.goto("/runs");
    const checkboxes = page.getByRole("checkbox", { name: /^Select run/ });
    await checkboxes.nth(0).check();
    await checkboxes.nth(1).check();

    await expect(page.getByText("2 selected")).toBeVisible();
    await page.getByRole("button", { name: "Re-judge", exact: true }).click();

    const dialog = page.getByRole("dialog");
    await expect(
      dialog.getByText(/Ask the judge panel again for 2 runs/),
    ).toBeVisible();
    await page.keyboard.press("Escape");
  });

  test("a large batch has to be typed out before it will run", async ({
    page,
  }) => {
    await page.goto("/runs");
    await page
      .getByRole("checkbox", { name: "Select every run on this page" })
      .check();
    await page.getByRole("button", { name: "Requeue", exact: true }).click();

    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Requeue" });
    await expect(confirm).toBeDisabled();
    await dialog.getByRole("textbox").fill("requeue");
    await expect(confirm).toBeEnabled();
    await page.keyboard.press("Escape");
  });
});

test.describe("the review queue", () => {
  test("j and k move a cursor through it", async ({ page }) => {
    await page.goto("/review");
    await expect(
      page
        .getByText("Nothing is waiting on you")
        .or(page.getByRole("button", { name: "Release" }).first()),
    ).toBeVisible();
    const empty = await page.getByText("Nothing is waiting on you").isVisible();
    test.skip(empty, "the seeded cohort left nothing held for review");

    await page.keyboard.press("j");
    await expect(page.locator("li.bg-accent\\/\\[0\\.07\\]")).toHaveCount(1);
  });

  test("releasing asks why, and will not proceed without an answer", async ({
    page,
  }) => {
    await page.goto("/review");
    await expect(
      page
        .getByText("Nothing is waiting on you")
        .or(page.getByRole("button", { name: "Release" }).first()),
    ).toBeVisible();
    const empty = await page.getByText("Nothing is waiting on you").isVisible();
    test.skip(empty, "the seeded cohort left nothing held for review");

    await page.getByRole("button", { name: "Release" }).first().click();
    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Release" });
    await expect(confirm).toBeDisabled();
    await dialog
      .getByRole("textbox")
      .fill("The tests need network access the sandbox blocks.");
    await expect(confirm).toBeEnabled();
    await page.keyboard.press("Escape");
  });
});

test.describe("keyboard", () => {
  test("? opens the shortcut list, and shortcuts do not fire while typing", async ({
    page,
  }) => {
    await page.goto("/search");
    const box = page.locator("input").first();
    await box.click();
    await box.fill("gj");
    await expect(page).toHaveURL(/\/search/);
    await expect(box).toHaveValue("gj");

    await page.keyboard.press("Escape");
    await page.locator("body").click({ position: { x: 5, y: 5 } });
    await page.keyboard.press("?");
    await expect(
      page.getByRole("dialog", { name: "Keyboard shortcuts" }),
    ).toBeVisible();
  });
});

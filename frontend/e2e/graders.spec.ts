import { expect, test, type Page } from "@playwright/test";

const KEY = process.env.GRADELLM_E2E_KEY ?? "";

test.skip(!KEY, "set GRADELLM_E2E_KEY to a service-account key to run these");
test.describe.configure({ mode: "serial" });

const BRIEF =
  "You review whatever this test asks about, in order, citing the file and " +
  "line for every finding, and saying plainly when something could not be checked.";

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

async function open(page: Page) {
  await page.goto("/settings/graders");
  await expect(
    page.getByRole("heading", { name: "Grader agents" }),
  ).toBeVisible();
}

async function define(page: Page, slug: string, skills: string[] = []) {
  await page.getByRole("button", { name: "Define a reviewer" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill(slug);
  await dialog.getByLabel("Identifier").fill(slug);
  await dialog.getByLabel("What it is for").fill("Defined by a browser test.");
  await dialog.getByLabel("Brief").fill(BRIEF);
  for (const skill of skills) {
    await dialog.getByRole("checkbox", { name: skill }).check();
  }
  await dialog.getByRole("button", { name: "Define" }).click();
  await expect(dialog).toBeHidden();
}

async function remove(page: Page, slug: string) {
  const row = page.locator("li", { hasText: slug }).first();
  await row.getByRole("button", { name: `Actions for ${slug}` }).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete reviewer" })
    .click();
}

test.describe("what a reviewer can be granted", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the escalation is spelled out rather than listed as checkboxes", async ({
    page,
  }) => {
    await open(page);

    const card = page
      .locator("section")
      .filter({ hasText: "What a reviewer can be granted" })
      .last();
    const execute = card.locator("summary", { hasText: "Run the submission" });
    await expect(execute.getByText("elevated", { exact: true })).toBeVisible();
    await execute.click();
    await expect(card.getByText(/running a stranger's code/i)).toBeVisible();
    await card
      .locator("summary", { hasText: "Manage its own scratch files" })
      .click();
    await expect(card.getByText(/no longer describing it/i)).toBeVisible();
  });

  test("searching by tool opens a reviewer with the skill and its prerequisites", async ({
    page,
  }) => {
    await open(page);
    const card = page
      .locator("section", { hasText: "What a reviewer can be granted" })
      .last();
    await card.getByLabel("Search grants").fill("write_probe_test");
    await card.getByLabel("Filter by risk").selectOption("high");
    await expect(
      card.getByText("No grants match these filters."),
    ).toBeVisible();
    await card.getByLabel("Filter by risk").selectOption("elevated");
    await card.locator("summary", { hasText: "Write its own tests" }).click();
    await expect(
      card.getByText("write_probe_test", { exact: true }),
    ).toBeVisible();
    await card
      .getByRole("button", { name: "Create reviewer with this skill" })
      .click();

    const dialog = page.getByRole("dialog");
    await expect(
      dialog.getByRole("checkbox", { name: "Write its own tests" }),
    ).toBeChecked();
    await expect(
      dialog.getByRole("checkbox", { name: "Run the submission" }),
    ).toBeChecked();
    const preview = dialog.getByRole("region", { name: "Effective tools" });
    await expect(preview).toContainText("write_probe_test");
    await dialog.getByLabel("Tool access").selectOption("selected");
    await dialog
      .getByRole("checkbox", { name: "Write its own tests" })
      .uncheck();
    await expect(preview).not.toContainText("write_probe_test");
    await dialog.getByRole("checkbox", { name: "Write its own tests" }).check();
    await expect(
      dialog.getByRole("checkbox", { name: "write_probe_test", exact: true }),
    ).not.toBeChecked();
    await expect(preview).not.toContainText("write_probe_test");
    await dialog.getByRole("button", { name: "Cancel" }).click();
  });

  test("the built-in three are offered as a starting point", async ({
    page,
  }) => {
    await open(page);

    const card = page
      .locator("section")
      .filter({ hasText: "The built-in three" })
      .last();
    await expect(card).toContainText("Correctness");
    await expect(card).toContainText("Security");
    await expect(
      card.getByRole("button", { name: "Copy" }).first(),
    ).toBeVisible();
  });

  test("copying a built-in fills the form with its brief", async ({ page }) => {
    await open(page);
    await page
      .locator("section", { hasText: "The built-in three" })
      .getByRole("button", { name: "Copy" })
      .first()
      .click();

    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("Identifier")).toHaveValue(/correctness/);
    await expect(dialog.getByLabel("Brief")).not.toHaveValue("");
    await dialog.getByRole("button", { name: "Cancel" }).click();
  });
});

test.describe("defining one", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("a read-only reviewer is created and reads as carrying no risk", async ({
    page,
  }) => {
    const slug = unique("e2e-reader");
    await open(page);
    await define(page, slug);

    const row = page.locator("li", { hasText: slug }).first();
    await expect(row).toBeVisible();
    await expect(row).toContainText("none");
    await expect(row).toContainText("read_file");
    await expect(row).not.toContainText("run_command");

    await remove(page, slug);
  });

  test("granting execution changes what the card says about it", async ({
    page,
  }) => {
    const slug = unique("e2e-runner");
    await open(page);
    await define(page, slug, ["Run the submission"]);

    const row = page.locator("li", { hasText: slug }).first();
    await expect(row).toContainText("elevated");
    await expect(row).toContainText("run_command");

    await remove(page, slug);
  });

  test("a prerequisite comes with the skill that needs it", async ({
    page,
  }) => {
    await open(page);
    await page.getByRole("button", { name: "Define a reviewer" }).click();
    const dialog = page.getByRole("dialog");

    await dialog.getByRole("checkbox", { name: "Write its own tests" }).check();

    await expect(
      dialog.getByRole("checkbox", { name: "Run the submission" }),
    ).toBeChecked();
    await dialog.getByRole("button", { name: "Cancel" }).click();
  });

  test("removing a prerequisite takes what depended on it", async ({
    page,
  }) => {
    await open(page);
    await page.getByRole("button", { name: "Define a reviewer" }).click();
    const dialog = page.getByRole("dialog");

    await dialog.getByRole("checkbox", { name: "Write its own tests" }).check();
    await dialog
      .getByRole("checkbox", { name: "Run the submission" })
      .uncheck();

    await expect(
      dialog.getByRole("checkbox", { name: "Write its own tests" }),
    ).not.toBeChecked();
    await dialog.getByRole("button", { name: "Cancel" }).click();
  });

  test("a brief too short to steer a model is refused in the server's words", async ({
    page,
  }) => {
    const slug = unique("e2e-thin");
    await open(page);
    await page.getByRole("button", { name: "Define a reviewer" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name", { exact: true }).fill(slug);
    await dialog.getByLabel("Identifier").fill(slug);
    await dialog.getByLabel("What it is for").fill("x");
    await dialog.getByLabel("Brief").fill("Check it.");
    await dialog.getByRole("button", { name: "Define" }).click();

    await expect(dialog).toContainText(/will not steer a model/i);
    await dialog.getByRole("button", { name: "Cancel" }).click();
  });
});

test.describe("trying one before trusting it", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the preview shows the prompt the agent would actually get", async ({
    page,
  }) => {
    const slug = unique("e2e-preview");
    await open(page);
    await define(page, slug);

    const row = page.locator("li", { hasText: slug }).first();
    await row.getByRole("button", { name: `Actions for ${slug}` }).click();
    await page.getByRole("menuitem", { name: "Preview its prompt" }).click();

    const dialog = page.getByRole("dialog");
    await expect(dialog.locator("pre")).toContainText(BRIEF.slice(0, 40));
    await expect(dialog.locator("pre")).toContainText(/honest gap/i);
    await expect(dialog).toContainText(/cannot drop it/i);
    await page.keyboard.press("Escape");

    await remove(page, slug);
  });

  test("a reviewer can be paused without losing its definition", async ({
    page,
  }) => {
    const slug = unique("e2e-pause");
    await open(page);
    await define(page, slug);

    let row = page.locator("li", { hasText: slug }).first();
    await row.getByRole("button", { name: `Actions for ${slug}` }).click();
    await page.getByRole("menuitem", { name: "Pause" }).click();

    await page.reload();
    row = page.locator("li", { hasText: slug }).first();
    await expect(row).toContainText("paused");

    await remove(page, slug);
  });

  test("deleting says what survives it", async ({ page }) => {
    const slug = unique("e2e-delete");
    await open(page);
    await define(page, slug);

    const row = page.locator("li", { hasText: slug }).first();
    await row.getByRole("button", { name: `Actions for ${slug}` }).click();
    await page.getByRole("menuitem", { name: "Delete…" }).click();

    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText(/keep their evidence/i);
    await dialog.getByRole("button", { name: "Delete reviewer" }).click();

    await page.reload();
    await expect(page.getByText(slug)).toHaveCount(0);
  });
});

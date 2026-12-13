import { expect, test, type Page } from "@playwright/test";

const KEY = process.env.GRADELLM_E2E_KEY ?? "";
const TENANT = process.env.GRADELLM_E2E_TENANT ?? "demo";
const ASSIGNMENT = process.env.GRADELLM_E2E_ASSIGNMENT ?? "";

test.skip(!KEY, "set GRADELLM_E2E_KEY to a service-account key to run these");
test.describe.configure({ mode: "serial" });

async function signIn(page: Page) {
  await page.goto("/signin");
  await page.evaluate(
    ([key, tenant]) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", tenant);
    },
    [KEY, TENANT],
  );
}

function unique(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}`;
}

async function open(page: Page) {
  await page.goto("/settings/tests");
  await expect(page.getByRole("heading", { name: "Tests" })).toBeVisible();
}

test.describe("defining tests", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("a suite is defined with a case and shows what it will run", async ({
    page,
  }) => {
    test.skip(
      !ASSIGNMENT,
      "set GRADELLM_E2E_ASSIGNMENT to an assignment title",
    );

    const slug = unique("browser");
    await open(page);

    await page.getByRole("button", { name: "Define a suite" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill(slug);
    await dialog.getByLabel("Identifier").fill(slug);
    await dialog.getByLabel("Assignment").selectOption({ label: ASSIGNMENT });
    await dialog.getByLabel("Scores which criterion").fill("correctness");
    await dialog.getByLabel("Working directory").fill("src");

    await dialog.getByRole("button", { name: "Add a case" }).click();
    await dialog.getByLabel("Key").fill("imports");
    await dialog.getByLabel("What it checks").fill("The module imports");
    await dialog.getByLabel("Command").fill("python -c 'import lru'");

    await dialog.getByRole("button", { name: "Define" }).click();
    await expect(dialog).toBeHidden();

    const row = page.getByRole("listitem").filter({ hasText: slug });
    await expect(row).toBeVisible();

    await row.getByRole("button", { name: /Actions for/ }).click();
    await page.getByRole("menuitem", { name: "Show what will run" }).click();

    const plan = page.getByRole("dialog");
    await expect(
      plan.getByText("cd src && python -c 'import lru'"),
    ).toBeVisible();
  });

  test("a suite attached to nothing is refused with the reason", async ({
    page,
  }) => {
    await open(page);
    await page.getByRole("button", { name: "Define a suite" }).click();

    const dialog = page.getByRole("dialog");
    const slug = unique("orphan");
    await dialog.getByLabel("Name").fill(slug);
    await dialog.getByLabel("Identifier").fill(slug);
    await dialog.getByRole("button", { name: "Define" }).click();

    await expect(
      dialog.getByText(/never reached by a run/).first(),
    ).toBeVisible();
  });

  test("an expectation that needs a value asks for one", async ({ page }) => {
    await open(page);
    await page.getByRole("button", { name: "Define a suite" }).click();

    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Add a case" }).click();

    await expect(dialog.getByLabel("Expected exit code")).toBeVisible();
    await dialog
      .getByLabel("Must be true")
      .selectOption({ label: "Standard output contains" });
    await expect(dialog.getByLabel("Expected")).toBeVisible();
    await expect(dialog.getByLabel("Expected exit code")).toBeHidden();
  });
});

test.describe("judging anything", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the panel answers with reasoning, not just a number", async ({
    page,
  }) => {
    await page.goto("/judge");
    await expect(
      page.getByRole("heading", { name: "Judge anything" }),
    ).toBeVisible();

    test.setTimeout(150_000);
    const judge = page.getByRole("button", { name: "Judge it" });
    await expect(judge).toBeDisabled();

    await page.getByLabel("Criterion").fill("Is this readable?");
    await page.getByLabel("Content").fill("def add(a, b):\n    return a + b\n");
    await expect(judge).toBeEnabled();

    await judge.click();

    await expect(page.getByText(/of 10$/)).toBeVisible({ timeout: 120_000 });
    await expect(page.getByText(/% sure/).first()).toBeVisible();
  });

  test("a file-only submission returns a grade and names the inspected file", async ({
    page,
  }) => {
    await page.goto("/judge");
    await page
      .getByLabel("Criterion")
      .fill("Does this design describe a queue?");
    await page.getByLabel("Files", { exact: true }).setInputFiles({
      name: "design.md",
      mimeType: "text/markdown",
      buffer: Buffer.from("# Queue\nWorkers claim jobs from a durable queue."),
    });
    await page.getByRole("checkbox", { name: /heuristic/ }).check();
    await page.getByRole("button", { name: "Judge it" }).click();
    await expect(
      page.getByRole("list", { name: "Inspected files" }),
    ).toContainText("design.md");
    await expect(page.getByText(/of 10$/)).toBeVisible();
  });

  test("a single judge says so rather than reporting agreement", async ({
    page,
  }) => {
    await page.goto("/judge");
    await page.getByLabel("Criterion").fill("Is this readable?");
    await page.getByLabel("Content").fill("x = 1\n");
    await page.getByRole("checkbox", { name: /heuristic/ }).check();
    await page.getByRole("button", { name: "Judge it" }).click();

    const single = page.getByText(
      /One judge responded\. Measuring disagreement requires at least two scores\./,
    );
    await expect(single).toBeVisible({ timeout: 60_000 });
  });
});

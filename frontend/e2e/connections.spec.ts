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

function uniqueLabel(prefix: string) {
  return `${prefix} ${Date.now().toString(36)}`;
}

async function openIntegrations(page: Page) {
  await page.goto("/integrations");
  await expect(
    page.getByRole("heading", { name: /Integrations/ }),
  ).toBeVisible();
}

test("the directory finds a connector, loads its mark and opens the matching setup", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/capabilities?section=integrations");
  for (const [q, src] of [
    ["Bale", "bale.svg"],
    ["Quera", "quera.svg"],
    ["Juniora", "juniora.svg"],
  ]) {
    await page.getByLabel("Search platforms").fill(q);
    const logo = page.locator('img[src$="/connectors/' + src + '"]').first();
    await logo.scrollIntoViewIfNeeded();
    await expect
      .poll(() => logo.evaluate((el) => (el as HTMLImageElement).naturalWidth))
      .toBeGreaterThan(0);
  }
  await page.getByLabel("Search platforms").fill("Amplitude");
  const setup = page.getByRole("button", {
    name: "Connect Amplitude",
    exact: true,
  });
  const logo = page.locator('img[src$="/connectors/amplitude-icon.svg"]');
  await expect(logo).toBeVisible();
  await expect
    .poll(() => logo.evaluate((el) => (el as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
  await setup.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Platform")).toHaveValue("amplitude");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(setup).toBeFocused();
  await expect(page.getByLabel("Search platforms")).toHaveValue("Amplitude");
});

async function addWebhook(page: Page, label: string) {
  await page.getByRole("button", { name: "Add connection" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();

  await dialog.getByLabel("Platform").selectOption("webhook");
  await dialog.getByLabel("Label").fill(label);
  await dialog.getByLabel("url").fill("https://example.com/hooks/gradellm");
  await dialog.getByLabel("signing secret").fill("a-real-signing-secret");
  await dialog.getByLabel("grade.released").check();
  await dialog.getByRole("button", { name: "Add" }).click();

  await expect(dialog).toBeHidden({ timeout: 15_000 });
}

function card(page: Page, label: string) {
  return page.locator("section", { hasText: label }).first();
}

async function remove(page: Page, label: string) {
  await card(page, label)
    .getByRole("button", { name: `Actions for ${label}` })
    .click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete connection" })
    .click();
  await expect(page.getByText(label, { exact: false })).toHaveCount(0);
}

test.describe("adding a connection", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("the form is built from the connectors the backend has installed", async ({
    page,
  }) => {
    await openIntegrations(page);
    await page.getByRole("button", { name: "Add connection" }).click();
    const platform = page.getByRole("dialog").getByLabel("Platform");

    await expect(
      platform.getByRole("option", { name: "Canvas LMS" }),
    ).toHaveCount(1);
    const titles = await platform.locator("option").allTextContents();
    expect(titles.some((title) => title.startsWith("Telegram"))).toBe(true);
    expect(titles.length).toBeGreaterThan(10);
  });

  test("choosing a platform reveals the fields that platform requires", async ({
    page,
  }) => {
    await openIntegrations(page);
    await page.getByRole("button", { name: "Add connection" }).click();
    const dialog = page.getByRole("dialog");

    await dialog.getByLabel("Platform").selectOption("canvas");
    await expect(dialog.getByLabel("base url")).toBeVisible();
    await expect(dialog.getByLabel("course id")).toBeVisible();

    await dialog.getByLabel("Platform").selectOption("webhook");
    await expect(dialog.getByLabel("course id")).toHaveCount(0);
    await expect(dialog.getByLabel("url")).toBeVisible();
  });

  test("a new connection appears with the inbound URL to hand over", async ({
    page,
  }) => {
    const label = uniqueLabel("E2E webhook");
    await openIntegrations(page);
    await addWebhook(page, label);

    const row = card(page, label);
    await expect(row).toBeVisible();
    await expect(row.getByText("/api/v1/webhooks/")).toBeVisible();

    await remove(page, label);
  });

  test("the server's own reason is shown when it refuses", async ({ page }) => {
    const label = uniqueLabel("E2E dup");
    await openIntegrations(page);
    await addWebhook(page, label);

    await page.getByRole("button", { name: "Add connection" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Platform").selectOption("webhook");
    await dialog.getByLabel("Label").fill(label);
    await dialog.getByLabel("url").fill("https://example.com/hooks/other");
    await dialog.getByRole("button", { name: "Add" }).click();

    await expect(dialog.getByRole("alert")).toContainText(label);
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await remove(page, label);
  });
});

test.describe("living with a connection", () => {
  test.beforeEach(async ({ page }) => signIn(page));

  test("a secret is never shown back, and editing does not erase it", async ({
    page,
  }) => {
    const label = uniqueLabel("E2E secret");
    await openIntegrations(page);
    await addWebhook(page, label);

    await expect(page.getByText("a-real-signing-secret")).toHaveCount(0);

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    await page.getByRole("menuitem", { name: "Edit…" }).click();

    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("signing secret")).toHaveValue("");
    await expect(dialog.getByText(/Set\./)).toBeVisible();

    const renamed = `${label} renamed`;
    await dialog.getByLabel("Label").fill(renamed);
    await dialog.getByRole("button", { name: "Save changes" }).click();
    await expect(dialog).toBeHidden({ timeout: 15_000 });

    await page.reload();
    await expect(card(page, renamed)).toBeVisible();
    await card(page, renamed)
      .getByRole("button", { name: `Actions for ${renamed}` })
      .click();
    await page.getByRole("menuitem", { name: "Edit…" }).click();
    await expect(page.getByRole("dialog").getByText(/Set\./)).toBeVisible();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Cancel" })
      .click();

    await remove(page, renamed);
  });

  test("a connection can be paused and resumed without losing its setup", async ({
    page,
  }) => {
    const label = uniqueLabel("E2E pause");
    await openIntegrations(page);
    await addWebhook(page, label);

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    await page.getByRole("menuitem", { name: "Pause" }).click();
    await expect(card(page, label).getByText("paused")).toBeVisible();

    await page.reload();
    await expect(card(page, label).getByText("paused")).toBeVisible();

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    await page.getByRole("menuitem", { name: /^Resume/ }).click();
    await expect(card(page, label).getByText("paused")).toHaveCount(0);

    await remove(page, label);
  });

  test("testing a sink checks it without delivering anything", async ({
    page,
  }) => {
    const label = uniqueLabel("E2E probe");
    await openIntegrations(page);
    await addWebhook(page, label);

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    await page.getByRole("menuitem", { name: "Test connection" }).click();

    await expect(card(page, label).getByRole("status")).toContainText(/sink/i);

    await remove(page, label);
  });

  test("syncing is offered only where it means something", async ({ page }) => {
    const label = uniqueLabel("E2E sink");
    await openIntegrations(page);
    await addWebhook(page, label);

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    const sync = page.getByRole("menuitem", { name: "Sync now" });
    await expect(sync).toBeDisabled();

    await page.keyboard.press("Escape");
    await remove(page, label);
  });

  test("deleting says what will break before it happens", async ({ page }) => {
    const label = uniqueLabel("E2E delete");
    await openIntegrations(page);
    await addWebhook(page, label);

    await card(page, label)
      .getByRole("button", { name: `Actions for ${label}` })
      .click();
    await page.getByRole("menuitem", { name: "Delete…" }).click();

    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText(/inbound URL stops accepting pushes/i);
    await dialog.getByRole("button", { name: "Delete connection" }).click();

    await page.reload();
    await expect(page.getByText(label, { exact: false })).toHaveCount(0);
  });
});

test("notification connectors can be found, configured and checked without delivery", async ({
  page,
}) => {
  await signIn(page);
  await openIntegrations(page);
  const label = uniqueLabel("Review notifications");
  await page.getByRole("button", { name: "Add connection" }).click();
  const dialog = page.getByRole("dialog");
  const filter = dialog.getByRole("searchbox", { name: "Find a connector" });
  const platform = dialog.getByLabel("Platform");
  await filter.fill("no-such-connector");
  await expect(dialog.getByText(/No matches/)).toBeVisible();
  await filter.fill("grade.released");
  for (const name of ["CloudEvents 1.0", "ntfy", "Gotify"]) {
    await expect(platform.getByRole("option", { name })).toHaveCount(1);
  }
  await filter.fill("NTFY");
  await expect(platform.getByRole("option")).toHaveCount(2);
  await platform.selectOption("ntfy");
  await dialog.getByLabel("endpoint url").fill("https://example.com");
  await dialog.getByLabel("topic").fill("test-grades");
  await dialog.getByLabel("Label", { exact: true }).fill(label);
  await dialog.getByLabel("run.needs_review").check();
  await dialog.getByLabel("Active").uncheck();
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  await expect(dialog.getByText(/ntfy needs: token/).first()).toBeVisible();
  await dialog.getByLabel("token").fill("test-ntfy-placeholder");
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  await expect(dialog).toBeHidden({ timeout: 15_000 });
  const search = page.getByRole("searchbox", { name: "Search connections" });
  await search.fill("no-such-connection");
  await expect(
    page.getByText("No connections match your search."),
  ).toBeVisible();
  await search.fill(label.toLowerCase());
  await expect(card(page, label)).toBeVisible();
  await card(page, label)
    .getByRole("button", { name: `Actions for ${label}` })
    .click();
  await page.getByRole("menuitem", { name: "Test connection" }).click();
  await expect(card(page, label).getByRole("status")).toContainText(/sink/i);
  await expect(page.getByText("test-ntfy-placeholder")).toHaveCount(0);
  await remove(page, label);
});

test("scopes a paused push destination to one assignment and preserves the scope on edit", async ({
  page,
}) => {
  await signIn(page);
  await openIntegrations(page);
  await page.getByRole("link", { name: /Push notifications/ }).click();
  await expect(
    page.getByRole("button", { name: "Push notifications", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Connect ntfy", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const label = uniqueLabel("Scoped push");
  await dialog.getByLabel("Label", { exact: true }).fill(label);
  await dialog.getByLabel("endpoint url").fill("https://example.com");
  await dialog.getByLabel("topic").fill("test-scope");
  await dialog.getByLabel("token").fill("synthetic-example");
  await dialog.getByLabel("Active").uncheck();
  await dialog.getByLabel("grade.released").check();
  await dialog.getByLabel("Send results for").selectOption("selected");
  const save = dialog.getByRole("button", { name: "Add", exact: true });
  await expect(save).toBeDisabled();
  const options = dialog.getByRole("group", { name: "Delivery assignments" });
  await options.getByRole("checkbox").first().check();
  const name = await options.locator("label").first().textContent();
  await save.click();
  await expect(dialog).toBeHidden();
  const row = card(page, label);
  await expect(row).toContainText("Selected assignments · 1");
  await row.getByRole("button", { name: "Actions for " + label }).click();
  await page.getByRole("menuitem", { name: "Edit…" }).click();
  await expect(dialog.getByLabel("Send results for")).toHaveValue("selected");
  await expect(options.getByRole("checkbox", { checked: true })).toHaveCount(1);
  await expect(
    options.locator("label").filter({ has: page.locator(":checked") }),
  ).toHaveText(name!);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await remove(page, label);
});

test("a paused gradebook preserves one local learner, assignment and remote account", async ({
  page,
  request,
}) => {
  const headers = { Authorization: "Bearer " + KEY, "X-Tenant": "demo" };
  const label = uniqueLabel("Sakai practice");
  const email = "gradebook-" + Date.now() + "@example.org";
  const created = await request.post("/api/v1/learners/", {
    headers,
    data: { display_name: label, email },
  });
  expect(created.status()).toBe(201);
  const learner = await created.json();
  let connectionId = "";
  try {
    await signIn(page);
    await openIntegrations(page);
    await page.getByRole("button", { name: "Add connection" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Platform").selectOption("sakai");
    await dialog.getByLabel("Label", { exact: true }).fill(label);
    await dialog.getByLabel("Active").uncheck();
    await dialog.getByLabel("base url").fill("https://example.com");
    await dialog.getByLabel("site id").fill("sandbox-course");
    await dialog.getByLabel("External assignment ID").fill("remote-task");
    await dialog.getByLabel("External student ID").fill("remote-734");
    await dialog.getByLabel("session token").fill("practice-only");
    await dialog.getByLabel("grade.released").check();
    await expect(dialog.getByLabel("Send results for")).toHaveCount(0);
    const assignment = dialog.getByLabel("Gradebook assignment");
    const [id] = await assignment.selectOption({ index: 1 });
    const learnerId = dialog.getByLabel("Workspace learner ID");
    const add = dialog.getByRole("button", { name: "Add", exact: true });
    await expect(add).toBeDisabled();
    await learnerId.fill("remote-734");
    await expect(add).toBeDisabled();
    await dialog.getByLabel("Find a learner").fill(email);
    await dialog.getByRole("button", { name: /Use learner/ }).click();
    await expect(learnerId).toHaveValue(learner.id);
    await expect(
      dialog.getByText("External student ID · remote-734"),
    ).toBeVisible();
    const response = page.waitForResponse(
      (reply) =>
        reply.url().endsWith("/api/v1/connections/") &&
        reply.request().method() === "POST",
    );
    await add.click();
    const saved = await (await response).json();
    connectionId = saved.id;
    expect(saved.is_active).toBe(false);
    expect(saved.config).toMatchObject({
      assignment_id: "remote-task",
      student_id: "remote-734",
      delivery_assignments: [id],
      delivery_learner_id: learner.id,
    });
    await expect(dialog).toBeHidden();
    const row = card(page, label);
    await expect(row).toContainText("One learner · one assignment");
    await row.getByRole("button", { name: "Actions for " + label }).click();
    await page.getByRole("menuitem", { name: "Edit…" }).click();
    await expect(assignment).toHaveValue(id);
    await expect(learnerId).toHaveValue(learner.id);
    await expect(dialog.getByLabel("External student ID")).toHaveValue(
      "remote-734",
    );
    await expect(dialog.getByText(label + " · " + email)).toBeVisible();
    await dialog.getByRole("button", { name: "Save changes" }).click();
    await expect(dialog).toBeHidden();
    const detail = await request.get(
      "/api/v1/connections/" + connectionId + "/",
      { headers },
    );
    expect((await detail.json()).config).toEqual(saved.config);
  } finally {
    if (connectionId)
      await request.delete("/api/v1/connections/" + connectionId + "/", {
        headers,
      });
    await request.delete("/api/v1/learners/" + learner.id + "/", { headers });
  }
});

test("the custom intake example uses the assignment slug and keeps keys private", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/integrations?view=catalog&task=import");
  await expect(
    page.getByRole("button", { name: "Import submissions" }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByText("Submit answers from your own app").click();
  const select = page.getByLabel("Example assignment");
  await expect(select.locator("option").nth(1)).toBeAttached();
  await select.selectOption({ index: 1 });
  const sample = await page.locator("details pre").first().textContent();
  expect(JSON.parse(sample!)).toMatchObject({
    assignment: await select.inputValue(),
    source: "course-portal",
    auto_evaluate: false,
  });
  expect(sample).not.toContain(KEY);
});

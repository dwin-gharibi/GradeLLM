import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const key = process.env.GRADELLM_E2E_KEY ?? "";
test.skip(!key, "requires a seeded workspace");
test.beforeEach(async ({ page }) => {
  await page.addInitScript((token) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", "demo");
  }, key);
});

test("from an installed tool to file inspection and a scoped reviewer", async ({
  page,
}) => {
  await page.goto("/plugins");
  await page.getByLabel("Search plugins").fill("inspect_json_shape");
  const card = page
    .locator("article")
    .filter({ hasText: "inspect_json_shape" });
  await card.getByText("Details").click();
  await expect(card.getByText("path", { exact: true })).toBeVisible();
  await card.getByRole("link", { name: /Try in Skill Lab/ }).click();
  await page.getByRole("button", { name: "Run inspection" }).click();
  const status = page.getByRole("main").getByRole("status");
  await expect(status).toContainText("score · 2/3");
  await page.getByLabel("Inspection input").fill("{");
  await expect(status).not.toContainText("score · 2/3");
  await page.getByRole("button", { name: "Run inspection" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Invalid JSON",
  );
  const file = page.locator('input[type="file"]');
  await file.setInputFiles({
    name: "huge.json",
    mimeType: "application/json",
    buffer: Buffer.alloc(65537),
  });
  await expect(page.getByText(/Choose a file of 64 KiB/)).toBeVisible();
  await file.setInputFiles({
    name: "data.json",
    mimeType: "application/json",
    buffer: Buffer.from('[{"points":7},{"points":9}]'),
  });
  await page.getByRole("button", { name: "Run inspection" }).click();
  await expect(status).toContainText("points · 2/2");
  await page.getByRole("button", { name: "Create reviewer" }).click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("checkbox", { name: /JSON structure/ }),
  ).toBeChecked();
  await expect(
    dialog.getByRole("checkbox", { name: /Run the submission/ }),
  ).not.toBeChecked();
  const name = "json-qa-" + Date.now();
  await dialog.getByLabel("Name", { exact: true }).fill(name);
  await dialog.getByLabel("Identifier").fill(name);
  await dialog.getByRole("button", { name: "Define", exact: true }).click();
  const reviewer = page.locator("li").filter({ hasText: name }).first();
  await expect(reviewer).toContainText("inspect_json_shape");
  await reviewer.getByRole("button", { name: "Actions for " + name }).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await page.getByRole("button", { name: "Delete reviewer" }).click();
  await expect(reviewer).toHaveCount(0);
});

for (const kind of ["skill", "plugin"]) {
  test(
    "create, edit, run, pause and remove a custom " + kind,
    async ({ page }) => {
      await page.goto("/extensions");
      const title = "Workspace " + kind + " " + Date.now();
      await page.getByRole("button", { name: "New " + kind }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Title").fill(title);
      await dialog.getByLabel("Description").fill("Review a sample");
      if (kind === "skill") {
        await dialog.getByLabel("Required terms").fill("Methods\nResults");
        await dialog.getByLabel("Sample text").fill("Methods and results");
      } else {
        await dialog.getByLabel("Package inventory").check();
        await dialog.getByLabel("JSON structure").check();
      }
      await dialog.getByRole("button", { name: "Create extension" }).click();
      const row = page.locator("article").filter({ hasText: title });
      await row.getByRole("button", { name: "Edit" }).click();
      await dialog.getByLabel("Description").fill("Updated inspection");
      await dialog.getByRole("button", { name: "Save changes" }).click();
      await expect(row).toContainText("Updated inspection");
      await row.getByRole("link", { name: /Try in Skill Lab/ }).click();
      await page.getByRole("button", { name: "Run inspection" }).click();
      await expect(page.getByRole("main").getByRole("status")).toContainText(
        kind === "skill" ? "Line 1 · Results" : "JSON structure · Root type",
      );
      await page.goto("/extensions");
      await row.getByRole("button", { name: "Pause" }).click();
      await expect(row.getByRole("button", { name: "Resume" })).toBeVisible();
      await expect(row.getByRole("link")).toHaveCount(0);
      await row.getByRole("button", { name: "Delete" }).click();
      await dialog.getByRole("button", { name: "Delete extension" }).click();
      await expect(row).toHaveCount(0);
    },
  );
}

test("MCP editor refuses invalid arguments and non-HTTPS discovery", async ({
  page,
}) => {
  await page.goto("/extensions");
  await page.getByRole("button", { name: "Connect MCP" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("Demo reference");
  await dialog.getByLabel("Description").fill("Course notes");
  await dialog.getByLabel("MCP endpoint").fill("http://example.org/mcp");
  await dialog
    .getByRole("button", { name: "Discover read-only tools" })
    .click();
  await expect(dialog.getByRole("alert")).toContainText("HTTPS endpoint");
  await dialog.getByLabel("Fixed JSON arguments").fill("[]");
  await dialog.getByRole("button", { name: "Create extension" }).click();
  await expect(dialog.getByRole("alert")).toContainText("JSON object");
});

test("catalog connects the selected platform with hidden credentials", async ({
  page,
}) => {
  await page.goto("/integrations?view=catalog");
  await page.getByRole("button", { name: "Recently added" }).click();
  await page.getByLabel("Search connectors").fill("Pushover");
  const result = page.locator("article").filter({ hasText: "Pushover" });
  await result.getByText("Setup details").click();
  await expect(result).toContainText("user key (secret)");
  await page.getByRole("button", { name: "Connect Pushover" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Platform")).toHaveValue("pushover");
  const title = "Paused push " + Date.now();
  await dialog.getByLabel("Label").fill(title);
  for (const key of ["app token", "user key"]) {
    await expect(dialog.getByLabel(key)).toHaveAttribute("type", "password");
    await dialog.getByLabel(key).fill("synthetic-value");
  }
  await dialog.getByLabel("Active").uncheck();
  await dialog.getByLabel("grade.released").check();
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  await expect(dialog).toBeHidden();
  await page.getByLabel("Search connections").fill(title);
  const card = page.locator("section", { hasText: title }).first();
  await expect(card).toBeVisible();
  await expect(card).not.toContainText("synthetic-value");
  await card.getByRole("button", { name: "Actions for " + title }).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await dialog.getByRole("button", { name: "Delete connection" }).click();
  await expect(card).toHaveCount(0);
});

for (const path of [
  "/skills",
  "/plugins",
  "/extensions",
  "/integrations?view=catalog",
]) {
  test("narrow screen and accessibility " + path, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 740 });
    await page.goto(path, { waitUntil: "networkidle" });
    await expect(
      page.getByRole("main").getByRole("heading", { level: 1 }),
    ).toBeVisible();
    if (path === "/skills") {
      await page
        .getByLabel("Choose an inspection")
        .selectOption("html_accessibility");
      await page.getByRole("button", { name: "Run inspection" }).click();
      await expect(page.getByRole("main").getByRole("status")).toContainText(
        "missing alt attribute",
      );
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
    const { violations } = await new AxeBuilder({ page })
      .include("main")
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(violations.map((v) => [v.id, v.nodes[0]?.target])).toEqual([]);
  });
}

test("catalog uses local logos and a failed logo preserves the connection action", async ({
  page,
}) => {
  await page.route("**/brand-icons/github.svg", (route) => route.abort());
  await page.goto("/integrations?view=catalog");
  const github = page
    .locator("article")
    .filter({ has: page.getByRole("heading", { name: /GitHub/i }) })
    .first();
  await expect(
    github.getByRole("button", { name: /Connect GitHub/i }),
  ).toBeVisible();
  await expect(github.locator("svg")).toHaveCount(1);
  await page.getByLabel("Search connectors").fill("GitLab");
  const gitlab = page.locator("article").filter({ hasText: "GitLab" }).first();
  await expect(gitlab.locator("img")).toHaveAttribute("loading", "lazy");
  expect(
    await gitlab.locator("img").evaluate((el: HTMLImageElement) => el.src),
  ).toBe(new URL("/brand-icons/gitlab.svg", page.url()).href);
});

test("workspace loader announces progress and honors reduced motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  let release!: () => void;
  const wait = new Promise<void>((done) => {
    release = done;
  });
  await page.route("**/api/v1/skills/", async (route) => {
    await wait;
    await route.continue();
  });
  try {
    await page.goto("/skills");
    const loader = page.locator(".grading-loader").first();
    await expect(loader).toBeVisible();
    await expect(loader.locator("rect").first()).toHaveCSS(
      "animation-name",
      "none",
    );
    await expect(
      page.getByRole("main").getByRole("status").first(),
    ).toContainText(/Loading|Opening/);
  } finally {
    release();
  }
  await expect(page.getByRole("heading", { name: "Skill Lab" })).toBeVisible();
});

test("the workspace guide opens in place without changing settings or running a grader", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const writes: string[] = [];
  page.on("request", (req) => {
    if (req.method() !== "GET" && req.url().includes("/api/v1/"))
      writes.push(req.url());
  });
  await page.goto("/settings/graders");
  const open = page.getByRole("button", { name: "Open illustrated guide" });
  await open.click();
  const guide = page.getByRole("dialog", { name: "Grader agents guide" });
  await expect(
    guide.getByRole("heading", { name: "Grader agents", exact: true }),
  ).toBeVisible();
  await guide.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    guide.getByRole("heading", { name: "Inspection" }),
  ).toBeVisible();
  await guide.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    guide.getByRole("heading", { name: "Run evidence" }),
  ).toBeVisible();
  await guide.getByRole("button", { name: "Done" }).click();
  await expect(open).toBeFocused();
  await expect(open.locator("svg").first()).toHaveCSS("transform", "none");
  expect(writes).toEqual([]);
});

test("long tables, filters and evidence stay inside a 320px phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 815 });
  for (const route of [
    "/submissions",
    "/learners",
    "/compare",
    "/scoreboards",
    "/evidence",
    "/judge",
  ]) {
    await page.goto(route, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      route,
    ).toBeLessThanOrEqual(320);
    await page.getByRole("button", { name: "Open illustrated guide" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
});

test("pin, hide and restore a library tool across page loads", async ({
  page,
}) => {
  await page.goto("/plugins");
  const search = page.getByLabel("Search plugins");
  await search.fill("inspect_json_shape");
  const card = page
    .locator("article")
    .filter({ hasText: "inspect_json_shape" });
  await card.getByRole("button", { name: /^Pin / }).click();
  await page.reload();
  await expect(page.locator("article").first()).toContainText(
    "inspect_json_shape",
  );
  await expect(card.getByRole("button", { name: /^Pin / })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await card.getByRole("button", { name: /^Hide / }).click();
  await expect(card).toHaveCount(0);
  await page.goto("/skills");
  await page.getByText(/Hidden in my library/).click();
  await page.getByRole("button", { name: /^Restore / }).click();
  await expect(
    page
      .getByRole("navigation", { name: "Inspections" })
      .getByText("JSON structure"),
  ).toBeVisible();
});

test("copy an installed inspection, reorder checks, edit and delete the copy from the libraries", async ({
  page,
}) => {
  await page.goto("/skills?skill=json_shape");
  const dialog = page.getByRole("dialog");
  const title = "Inspection copy " + Date.now();
  await page.getByRole("button", { name: "Customize a copy" }).click();
  await expect(
    dialog.getByRole("checkbox", { name: "JSON structure", exact: true }),
  ).toBeChecked();
  await dialog.getByLabel("Title").fill(title);
  await dialog
    .getByRole("checkbox", { name: "Package inventory", exact: true })
    .check();
  await dialog
    .getByRole("button", { name: "Move Package inventory up" })
    .click();
  await expect(
    dialog.getByRole("button", { name: "Move Package inventory up" }),
  ).toBeDisabled();
  await dialog.getByRole("button", { name: "Remove JSON structure" }).click();
  await dialog
    .getByRole("checkbox", { name: "JSON structure", exact: true })
    .check();
  await dialog
    .getByLabel("Sample text")
    .fill('{"name":"sample","dependencies":{}}');
  await dialog.getByRole("button", { name: "Create extension" }).click();
  const copy = page.getByRole("link", { name: title, exact: true });
  const selected = new URL(
    await copy.evaluate((node) => (node as HTMLAnchorElement).href),
  ).searchParams.get("skill");
  const preview = page.waitForRequest(
    (req) => req.url().endsWith("/skills/preview/") && req.method() === "POST",
  );
  await copy.click();
  await page.getByRole("button", { name: "Run inspection" }).click();
  expect((await preview).postDataJSON()).toEqual({
    skill: selected,
    text: '{"name":"sample","dependencies":{}}',
  });
  await expect(page.getByRole("main").getByRole("status")).toContainText(
    "Package inventory",
  );
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await dialog.getByLabel("Description").fill("Changed from Skill Lab");
  await dialog.getByLabel("Sample text").fill('{"name":"revised"}');
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Changed from Skill Lab")).toBeVisible();
  await expect(page.getByLabel("Inspection input")).toHaveValue(
    '{"name":"revised"}',
  );
  await expect(page.getByRole("main").getByRole("status")).toContainText(
    "Run the inspection",
  );
  await page.getByLabel("Inspection input").fill('{"name":"draft"}');
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await dialog.getByLabel("Sample text").fill('{"name":"new sample"}');
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByLabel("Inspection input")).toHaveValue(
    '{"name":"draft"}',
  );
  await page.getByRole("button", { name: "Reset sample" }).click();
  await expect(page.getByLabel("Inspection input")).toHaveValue(
    '{"name":"new sample"}',
  );
  await page.goto("/plugins");
  await page.getByLabel("Search plugins").fill(title);
  const entry = page.locator("article").filter({ hasText: title });
  await entry.getByRole("button", { name: "Duplicate" }).click();
  await expect(dialog.getByLabel("Title")).toHaveValue("Copy of " + title);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await entry.getByRole("button", { name: "Delete", exact: true }).click();
  await dialog.getByRole("button", { name: "Delete extension" }).click();
  await expect(dialog).toBeHidden();
  await expect(entry).toHaveCount(0);
  await page.goto("/skills?skill=json_shape");
  await expect(
    page.getByRole("heading", { name: "JSON structure" }),
  ).toBeVisible();
});

test("appearance is keyboard accessible, local, reversible and usable on a phone", async ({
  page,
}) => {
  await page.goto("/skills");
  const open = page.getByRole("button", { name: "Customize appearance" });
  await open.press("Enter");
  const dialog = page.getByRole("dialog");
  await dialog.getByText("Coral", { exact: true }).click();
  await dialog.getByText("Bold", { exact: true }).click();
  await dialog.getByText("Compact", { exact: true }).click();
  await dialog.getByText("Reduce motion", { exact: true }).click();
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-icons", "bold");
  await expect(html).toHaveAttribute("data-density", "compact");
  const scan = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(scan.violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
  await page.reload();
  await expect(html).toHaveAttribute("data-accent", "coral");
  await expect(html).toHaveAttribute("data-motion", "reduce");
  await page.setViewportSize({ width: 320, height: 670 });
  await page.getByRole("button", { name: "Sections", exact: true }).click();
  await open.click();
  await dialog.getByText("Amber", { exact: true }).click();
  await expect(html).toHaveAttribute("data-accent", "amber");
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await dialog.getByRole("button", { name: "Reset appearance" }).click();
  await expect(html).toHaveAttribute("data-motion", "system");
  await expect(html).toHaveAttribute("data-icons", "outline");
  await expect(html).toHaveAttribute("data-depth", "flat");
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(dialog).toBeHidden();
});

test("compare wraps long evidence identifiers and observations without hiding either side", async ({
  page,
}) => {
  const left = "00000000-0000-4000-8000-000000000001",
    right = "00000000-0000-4000-8000-000000000002";
  const summary = "test_evicts_least_recently_used_" + "fixture_".repeat(15);
  const path = "src/" + "nested_folder_".repeat(10) + "/cache.py";
  await page.setViewportSize({ width: 320, height: 720 });
  for (const id of [left, right]) {
    await page.route("**/api/v1/runs/" + id + "/", (route) =>
      route.fulfill({
        json: {
          id,
          created_at: "2026-01-01T12:00:00Z",
          submission: id,
          grade: null,
          criterion_scores: [],
          manifest: { rubric: id },
        },
      }),
    );
    await page.route("**/api/v1/runs/" + id + "/timeline/", (route) =>
      route.fulfill({
        json: [
          {
            key: "function_".repeat(12),
            asset: path,
            summary: summary + id,
            confidence: 0.93,
            severity: "info",
            modality: "static",
          },
        ],
      }),
    );
  }
  await page.goto("/compare?left=" + left + "&right=" + right);
  for (const id of [left, right])
    await expect(page.getByText(summary + id)).toBeVisible();
  await expect(page.getByText(path, { exact: true })).toBeVisible();
  for (const dir of ["ltr", "rtl"]) {
    await page.evaluate((value) => {
      document.documentElement.dir = value;
    }, dir);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
    for (const id of [left, right]) {
      const box = await page.getByText(summary + id).boundingBox();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(320);
    }
  }
});

test("unread badge keeps sufficient contrast at each severity in both themes", async ({
  page,
}) => {
  for (const severity of ["info", "warning", "critical"]) {
    const endpoint = "**/api/v1/notifications/summary/";
    await page.route(endpoint, (route) =>
      route.fulfill({
        json: {
          unread: 105,
          highest_severity: severity,
          by_severity: { [severity]: 105 },
          latest_at: null,
        },
      }),
    );
    await page.goto("/skills");
    const bell = page.getByRole("button", {
      name: "Notifications, 105 unread",
    });
    await expect(bell).toHaveText("99+");
    for (const theme of ["Light", "Dark"]) {
      await page.getByRole("radio", { name: theme, exact: true }).click();
      await expect(page.locator("html")).toHaveAttribute(
        "data-theme",
        theme.toLowerCase(),
      );
      const scan = await new AxeBuilder({ page })
        .include('button[aria-label="Notifications, 105 unread"]')
        .withRules(["color-contrast"])
        .analyze();
      expect(
        scan.violations.map((v) => v.id),
        severity + " in " + theme,
      ).toEqual([]);
    }
    await page.unroute(endpoint);
  }
});

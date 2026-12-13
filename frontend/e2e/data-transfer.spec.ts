import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };

test.skip(!key, "Requires a seeded workspace key with assignment access.");

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
});

test("check a file, cancel, confirm a single assignment and download it as CSV", async ({
  page,
  request,
}) => {
  const slug = "transfer-" + randomUUID();
  const title = "Transfer sample " + slug;
  const waitForImport = () =>
    page.waitForResponse(
      (reply) =>
        reply.url().endsWith("/api/v1/exports/transfer/assignments/") &&
        reply.request().method() === "POST",
    );
  await page.goto("/assignments");
  await page
    .getByRole("link", { name: "Import or export assignments" })
    .click();
  await expect(page.getByLabel("Dataset", { exact: true })).toHaveValue(
    "assignments",
  );
  await page.getByRole("button", { name: "Import", exact: true }).click();
  const template = page.waitForEvent("download");
  await page.getByRole("button", { name: "CSV template" }).click();
  expect((await template).suggestedFilename()).toBe("assignments-template.csv");

  const file = page.getByLabel("Import file", { exact: true });
  const preview = page.getByRole("button", { name: "Preview import" });
  const review = page.getByRole("button", { name: "Review and import" });
  await file.setInputFiles({
    name: "duplicates.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      ["slug,title", slug + ",One", slug + ",Two"].join("\n"),
    ),
  });
  await preview.click();
  const errors = page.getByRole("list", { name: "Import errors" });
  await expect(errors).toContainText("Row 2");
  await expect(review).toHaveCount(0);
  await file.setInputFiles({
    name: "corrected.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify([{ slug, title }])),
  });
  await expect(errors).toHaveCount(0);
  const checking = waitForImport();
  await preview.click();
  const checked = await checking;
  expect(checked.request().postDataJSON()).toMatchObject({
    apply: false,
    format: "json",
  });
  expect(await checked.json()).toMatchObject({
    valid: true,
    applied: 0,
    count: 1,
  });
  await expect(
    page.getByRole("region", { name: "Import preview" }),
  ).toContainText(title);
  await review.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  const lookup = await request.get("/api/v1/assignments/?slug=" + slug, {
    headers,
  });
  expect((await lookup.json()).count).toBe(0);
  await review.click();
  const applying = waitForImport();
  await dialog.getByRole("button", { name: "Confirm import" }).click();
  const created = await applying;
  const result = await created.json();
  expect(result.rows[0].id).toMatch(/^[0-9a-f-]{36}$/i);
  const detail = "/api/v1/assignments/" + result.rows[0].id + "/";
  const stored = await request.get(detail, { headers });
  expect((await stored.json()).slug).toBe(slug);
  try {
    expect(created.request().postDataJSON()).toMatchObject({
      apply: true,
      format: "json",
    });
    expect(result.applied).toBe(1);
    await expect(
      page.getByText("Import complete", { exact: true }),
    ).toBeVisible();
    await expect(review).toHaveCount(0);
    await page.getByRole("button", { name: "Export", exact: true }).click();
    const saving = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download CSV" }).click();
    const download = await saving;
    expect(download.suggestedFilename()).toBe("gradellm-assignments.csv");
    const path = await download.path();
    if (!path) throw new Error("The CSV download did not complete.");
    const csv = await readFile(path, "utf8");
    expect(csv.includes(slug)).toBe(true);
  } finally {
    const removed = await request.delete(detail, { headers });
    expect(removed.status()).toBe(204);
  }
});

test("a read-only reviewer can export reports and grades without import controls", async ({
  page,
}) => {
  await page.route("**/api/v1/me/", async (route) => {
    const response = await route.fetch();
    const permissions = ["run.read", "submission.read"];
    await route.fulfill({
      response,
      json: { ...(await response.json()), permissions, scopes: permissions },
    });
  });
  await page.goto("/exports?dataset=reports");
  const dataset = page.getByLabel("Dataset", { exact: true });
  await expect(dataset).toHaveValue("reports");
  await expect(
    dataset.getByRole("option", { name: "Assignments" }),
  ).toHaveCount(0);
  await page.getByLabel("Export format", { exact: true }).selectOption("pdf");
  await expect(
    page.getByRole("button", { name: "Download PDF" }),
  ).toBeEnabled();
  await dataset.selectOption("grades");
  await expect(
    page.getByRole("heading", { name: "Export grades" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Import", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New export" })).toHaveCount(0);
});

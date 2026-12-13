import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const sandboxes = "/api/v1/sandbox-profiles/";
const graders = "/api/v1/graders/";

test.skip(
  !key,
  "Requires a workspace key with tenant.manage, rubric.read and rubric.write.",
);

test("a named Docker sandbox can be assigned to a reviewer and is protected while in use", async ({
  page,
  request,
}) => {
  const nonce = randomUUID();
  const title = "Docker coursework " + nonce;
  const slug = "e2e-sandbox-" + nonce;
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  const posted = (path: string) =>
    page.waitForResponse(
      (reply) =>
        reply.url().endsWith(path) && reply.request().method() === "POST",
    );
  await page.goto("/settings/sandboxes");
  const add = page.getByRole("button", { name: "New sandbox" });
  await expect(add).toBeVisible();
  const dialog = page.getByRole("dialog");
  const starter = page.getByRole("button", { name: /^OpenSandbox/ });
  if (await starter.isVisible()) {
    await starter.click();
    await expect(dialog.getByLabel("Provider")).toHaveValue("opensandbox");
    await expect(dialog.getByLabel("Sandbox name")).toHaveValue(
      "OpenSandbox runner",
    );
    await expect(dialog.getByLabel("Target ID")).toHaveValue("opensandbox");
    await expect(dialog.getByLabel("Memory (MB)")).toHaveValue("512");
    await dialog.getByRole("button", { name: "Cancel" }).click();
  }
  await add.click();
  await dialog.getByLabel("Sandbox name").fill(title);
  await dialog.getByLabel("Provider").selectOption("opensandbox");
  await expect(dialog.getByLabel("Target ID")).toHaveValue("opensandbox");
  await dialog.getByLabel("Provider").selectOption("docker");
  await expect(dialog.getByLabel("Target ID")).toHaveValue("docker");
  await dialog.getByLabel("Command limit").fill("7");
  const creating = posted(sandboxes);
  await dialog.getByRole("button", { name: "Create sandbox" }).click();
  const response = await creating;
  expect(response.status()).toBe(201);
  const sandbox = await response.json();
  expect(sandbox.title).toBe(title);
  expect(sandbox.id).toMatch(/^[0-9a-f-]{36}$/i);
  const path = sandboxes + sandbox.id + "/";
  let reviewer: string | undefined;
  try {
    expect(sandbox).toMatchObject({
      provider: "docker",
      target: "docker",
      configured: true,
      max_commands: 7,
    });
    await expect(dialog).toBeHidden();
    const row = page.locator("li", { hasText: title }).first();
    await expect(
      row.getByRole("button", { name: "Check connection" }),
    ).toBeEnabled();
    await row.getByRole("link", { name: "New reviewer" }).click();
    const selection = dialog.getByLabel("Named sandbox");
    const mode = dialog.getByLabel("Sandbox mode");
    await expect(selection).toHaveValue(sandbox.id);
    await expect(mode).toHaveValue("isolated");
    await expect(mode).toBeDisabled();
    await selection.selectOption("");
    await expect(mode).toBeEnabled();
    await mode.selectOption("shared");
    await selection.selectOption(sandbox.id);
    await expect(mode).toHaveValue("isolated");
    await dialog.getByLabel("Name", { exact: true }).fill(slug);
    await dialog.getByLabel("Identifier").fill(slug);
    await dialog
      .getByLabel("What it is for")
      .fill("Review text in a private copy.");
    await dialog
      .getByLabel("Brief")
      .fill(
        "Inspect the README file and cite the line containing the project description. Report any missing file.",
      );
    const saving = posted(graders);
    await dialog.getByRole("button", { name: "Define", exact: true }).click();
    const created = await saving;
    expect(created.status()).toBe(201);
    const profile = await created.json();
    expect(profile.slug).toBe(slug);
    expect(profile.id).toMatch(/^[0-9a-f-]{36}$/i);
    reviewer = graders + profile.id + "/";
    expect(profile).toMatchObject({
      sandbox_mode: "isolated",
      sandbox_profile: sandbox.id,
      sandbox_title: title,
    });
    await expect(dialog).toBeHidden();
    await expect(page.locator("li", { hasText: slug }).first()).toContainText(
      title,
    );
    await page.goto("/settings/sandboxes");
    await expect(row).toContainText("1 reviewer");
    await row.getByRole("button", { name: "Actions for " + title }).click();
    await expect(
      page.getByRole("menuitem", { name: "Delete…" }),
    ).toBeDisabled();
    await page.getByRole("menuitem", { name: "Edit…" }).click();
    await expect(dialog.getByLabel("Provider")).toBeDisabled();
    await expect(dialog.getByLabel("Target ID")).toBeDisabled();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await row.getByRole("button", { name: "Actions for " + title }).click();
    await page.getByRole("menuitem", { name: "Pause…" }).click();
    await dialog.getByRole("button", { name: "Pause sandbox" }).click();
    await expect(row).toContainText("Paused");
    await page.goto("/settings/graders");
    const assigned = page.locator("li", { hasText: slug }).first();
    await assigned.getByRole("button", { name: "Actions for " + slug }).click();
    await page.getByRole("menuitem", { name: "Pause" }).click();
    await expect(assigned).toContainText("paused");
    const persisted = await request.get(reviewer, { headers });
    expect(await persisted.json()).toMatchObject({
      is_active: false,
      sandbox_profile: sandbox.id,
    });
  } finally {
    if (reviewer)
      expect((await request.delete(reviewer, { headers })).status()).toBe(204);
    expect((await request.delete(path, { headers })).status()).toBe(204);
  }
});

test("a sandbox connection check shows the worker's actual result", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.GRADELLM_E2E_SANDBOX_CHECK !== "1",
    "Opt in on an isolated deployment to start a disposable worker session.",
  );
  test.setTimeout(185_000);
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  const title = "Connection check " + randomUUID();
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  const create = await request.post(sandboxes, {
    headers,
    data: { title, provider: "docker", target: "docker" },
  });
  expect(create.status()).toBe(201);
  const profile = await create.json();
  const path = sandboxes + profile.id + "/";
  try {
    await page.goto("/settings/sandboxes");
    const row = page.locator("li", { hasText: title }).first();
    const start = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" && r.url().endsWith(path + "check/"),
    );
    const check = row.getByRole("button", { name: "Check connection" });
    await check.click();
    const queued = await start;
    expect(queued.status()).toBe(202);
    expect(queued.request().postDataJSON()).toEqual({});
    const { check_id } = await queued.json();
    expect(check_id).toBeTruthy();
    const final = await page.waitForResponse(
      async (r) => {
        const url = new URL(r.url());
        if (
          r.request().method() !== "GET" ||
          !url.pathname.endsWith(path + "check/") ||
          url.searchParams.get("check_id") !== check_id ||
          !r.ok()
        )
          return false;
        return ["passed", "failed"].includes((await r.json()).status);
      },
      { timeout: 155_000 },
    );
    const report = await final.json();
    expect(report.provider).toBe("docker");
    expect(report.detail).toBeTruthy();
    const status = row.getByRole("status");
    await expect(status).toContainText("Connection " + report.status);
    await expect(status).toContainText(report.detail);
    await expect(check).toBeEnabled();
  } finally {
    expect((await request.delete(path, { headers })).status()).toBe(204);
  }
});

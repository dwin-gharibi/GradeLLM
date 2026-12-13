import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const profiles = "/api/v1/graders/";

test.skip(
  !key,
  "Requires a seeded workspace key with rubric read and write access.",
);

test("reviewers retain a narrowed tool grant, sandbox and harness after editing", async ({
  page,
  request,
}) => {
  const slug = "e2e-grants-" + randomUUID();
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  await page.goto("/settings/graders");
  await page.getByRole("button", { name: "Define a reviewer" }).click();
  const dialog = page.getByRole("dialog");
  const sandbox = dialog.getByLabel("Sandbox mode");
  const harness = dialog.getByLabel("Harness");
  const access = dialog.getByLabel("Tool access");
  const effective = dialog.getByRole("region", { name: "Effective tools" });
  const tool = (name: string) =>
    dialog.getByRole("checkbox", { name, exact: true });
  const actions = page.getByRole("button", { name: "Actions for " + slug });

  await dialog.getByLabel("Name", { exact: true }).fill(slug);
  await dialog.getByLabel("Identifier").fill(slug);
  await dialog.getByLabel("What it is for").fill("Synthetic file review.");
  await dialog
    .getByLabel("Brief")
    .fill(
      "Read README.md and cite the line that explains the expected input. Report a missing file explicitly.",
    );
  await expect(sandbox).toHaveValue("shared");
  await expect(harness).toHaveValue("standard");
  await expect(access).toHaveValue("all");
  await access.selectOption("none");
  await expect(effective.locator("code")).toHaveCount(0);
  await expect(
    dialog.getByRole("checkbox", { name: "Read the submission" }),
  ).toBeChecked();
  await access.selectOption("all");

  const execution = dialog.getByRole("checkbox", {
    name: "Run the submission",
  });
  await execution.check();
  await expect(effective).toContainText("run_command");
  await sandbox.selectOption("read_only");
  await expect(effective).toContainText("read_file");
  await expect(effective).not.toContainText(/run_command|run_tests/);
  await sandbox.selectOption("isolated");
  await execution.uncheck();
  await harness.selectOption("focused");
  await access.selectOption("selected");
  for (const name of ["grep", "glob", "list_assets"]) {
    await tool(name).uncheck();
  }
  await expect(tool("read_file")).toBeChecked();
  await expect(tool("ls")).toBeChecked();
  await expect(effective).not.toContainText(
    /grep|glob|list_assets|run_command/,
  );

  const creating = page.waitForResponse(
    (reply) =>
      reply.url().endsWith(profiles) && reply.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Define", exact: true }).click();
  const created = await creating;
  expect(created.status()).toBe(201);
  const profile = await created.json();
  expect(profile.slug).toBe(slug);
  expect(profile.id).toMatch(/^[0-9a-f-]{36}$/i);
  const detail = profiles + profile.id + "/";
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  try {
    expect(profile.sandbox_mode).toBe("isolated");
    expect(profile.harness).toBe("focused");
    expect(profile.model_call_limit).toBe(3);
    expect([...profile.tool_allowlist].sort()).toEqual(["ls", "read_file"]);
    expect([...profile.tools].sort()).toEqual(["ls", "read_file"]);
    await expect(dialog).toBeHidden();
    await page.reload();
    await actions.click();
    await page.getByRole("menuitem", { name: "Edit…" }).click();
    await expect(sandbox).toHaveValue("isolated");
    await expect(harness).toHaveValue("focused");
    await expect(access).toHaveValue("selected");
    await expect(tool("grep")).not.toBeChecked();
    await expect(tool("ls")).toBeChecked();
    await tool("ls").uncheck();
    await sandbox.selectOption("read_only");
    await harness.selectOption("standard");
    await expect(effective).toContainText("read_file");

    const editing = page.waitForResponse(
      (reply) =>
        reply.url().endsWith(detail) && reply.request().method() === "PATCH",
    );
    await dialog.getByRole("button", { name: "Save changes" }).click();
    expect((await editing).status()).toBe(200);
    await expect(dialog).toBeHidden();
    const saved = await request.get(detail, { headers });
    expect(saved.status()).toBe(200);
    expect(await saved.json()).toMatchObject({
      slug,
      sandbox_mode: "read_only",
      harness: "standard",
      model_call_limit: null,
      tool_allowlist: ["read_file"],
      tools: ["read_file"],
    });

    await page.reload();
    await actions.click();
    await page.getByRole("menuitem", { name: "Preview its prompt" }).click();
    const preview = dialog.locator("dl");
    await expect(preview).toContainText("Read-only");
    await expect(preview).toContainText("Standard");
    await expect(preview).toContainText("Selected tools");
    await expect(
      preview.locator("dd").filter({ hasText: "read_file" }),
    ).toHaveText("read_file");
    await expect(dialog.locator("pre")).toContainText("Read README.md");
  } finally {
    const removed = await request.delete(detail, { headers });
    expect(removed.status()).toBe(204);
  }
});

import { randomUUID } from "node:crypto";
import { expect, test as base, type Page } from "@playwright/test";
import type { Definition } from "../src/lib/extensions";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const extensions = "/api/v1/extensions/";
const sample = "# Methodology\n# Method\nmethod TODO todo";

const test = base.extend<{ save: () => Promise<Definition> }>({
  save: async ({ page, request }, provide) => {
    const created: string[] = [];
    try {
      await provide(async () => {
        const saving = page.waitForResponse(
          (res) =>
            res.url().endsWith(extensions) && res.request().method() === "POST",
        );
        const editor = page.getByRole("dialog");
        await editor.getByRole("button", { name: "Create extension" }).click();
        const response = await saving;
        expect(response.status()).toBe(201);
        const saved: Definition = await response.json();
        expect(saved.id).toMatch(/^[0-9a-f-]{36}$/i);
        created.push(saved.id);
        await expect(editor).toBeHidden();
        return saved;
      });
    } finally {
      for (const id of created.reverse()) {
        const removed = await request.delete(extensions + id + "/", {
          headers: { Authorization: "Bearer " + key, "X-Tenant": tenant },
        });
        expect.soft(removed.status()).toBe(204);
      }
    }
  },
});

test.skip(
  !key,
  "Requires a seeded workspace with extension management access.",
);
test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  await page.goto("/extensions");
});

function row(page: Page, title: string) {
  return page.getByRole("article").filter({
    has: page.getByRole("heading", { name: title, exact: true }),
  });
}

async function startSkill(page: Page) {
  await page.getByRole("button", { name: "New skill" }).click();
  const editor = page.getByRole("dialog");
  await editor.getByLabel("Title").fill("Sections " + randomUUID());
  await editor
    .getByLabel("Description")
    .fill("Review method and unfinished text.");
  await editor.getByLabel("Required terms").fill("Method");
  await editor.getByLabel("Terms to avoid").fill("TODO");
  await editor.getByLabel("Sample text").fill(sample);
  return editor;
}

async function runSample(page: Page) {
  const checking = page.waitForResponse(
    (res) =>
      res.url().endsWith(extensions + "preview/") &&
      res.request().method() === "POST",
  );
  const editor = page.getByRole("dialog");
  await editor.getByRole("button", { name: "Run sample" }).click();
  const response = await checking;
  expect(response.status()).toBe(200);
  const { findings }: { findings: string[] } = await response.json();
  await expect(editor.getByRole("status").getByRole("listitem")).toHaveText(
    findings,
  );
  return findings;
}

test("preview and persist whole-word, case-sensitive required and avoided phrases", async ({
  page,
  save,
}) => {
  const editor = await startSkill(page);
  expect(await runSample(page)).toEqual([
    "Line 1 · Method · 3 found",
    "Avoid · Line 3 · TODO · 2 found",
  ]);
  await editor.getByLabel("Whole words only").check();
  await expect(editor.getByRole("status")).toContainText(
    "Run the sample again",
  );
  await editor.getByLabel("Case sensitive").check();
  await editor.getByLabel("Terms to avoid").fill("Method");
  await expect(
    editor.getByRole("button", { name: "Run sample" }),
  ).toBeDisabled();
  await expect(
    editor.getByRole("button", { name: "Create extension" }),
  ).toBeDisabled();
  await editor.getByLabel("Terms to avoid").fill("TODO\ndebug");
  const draft = await runSample(page);
  expect(draft).toEqual([
    "Line 2 · Method · 1 found",
    "Avoid · Line 3 · TODO · 1 found",
    "Absent as requested · debug",
  ]);
  const skill = await save();
  expect(skill).toMatchObject({
    match_mode: "whole_word",
    case_sensitive: true,
    terms: ["Method"],
    avoid_terms: ["TODO", "debug"],
  });
  await page.reload();
  const entry = row(page, skill.title);
  await entry.getByRole("button", { name: "Edit" }).click();
  await expect(editor.getByLabel("Whole words only")).toBeChecked();
  await expect(editor.getByLabel("Case sensitive")).toBeChecked();
  await expect(editor.getByLabel("Terms to avoid")).toHaveValue("TODO\ndebug");
  await editor.getByRole("button", { name: "Cancel" }).click();
  await entry.getByRole("link", { name: "Try in Skill Lab" }).click();
  await expect(page.getByLabel("Inspection input")).toHaveValue(sample);
  await page.getByRole("button", { name: "Run inspection" }).click();
  for (const finding of draft) {
    await expect(page.getByRole("main").getByRole("status")).toContainText(
      finding,
    );
  }
});

test("combine a skill and an installed inspection, then pause and resume dependencies", async ({
  page,
  save,
}) => {
  const editor = await startSkill(page);
  const skill = await save();
  const skillRow = row(page, skill.title);
  await page.getByRole("button", { name: "New plugin" }).click();
  await editor.getByLabel("Title").fill("Report " + randomUUID());
  await editor
    .getByLabel("Description")
    .fill("Review report headings and section terms.");
  const check = (name: string) =>
    editor.getByRole("checkbox", { name, exact: true });
  await check(skill.title).check();
  await check("Markdown outline").check();
  await check("CSV quality").check();
  await check("JSON structure").check();
  await expect(check("Package inventory")).toBeDisabled();
  await check("CSV quality").uncheck();
  await check("JSON structure").uncheck();
  await editor
    .getByRole("button", { name: "Move Markdown outline up" })
    .click();
  await expect(editor.getByLabel("Sample text")).toHaveValue(sample);
  const findings = await runSample(page);
  expect(findings[0]).toBe("Markdown outline · 2 ATX headings");
  expect(findings).toContain(skill.title + " · Line 1 · Method · 3 found");
  const plugin = await save();
  expect(plugin.checks).toEqual(["document_outline", skill.name]);
  const pluginRow = row(page, plugin.title);
  await skillRow.getByRole("button", { name: "Pause" }).click();
  await expect(editor).toContainText(plugin.title);
  await editor.getByRole("button", { name: "Pause skill and plugins" }).click();
  await expect(
    pluginRow.getByRole("button", { name: "Resume" }),
  ).toBeDisabled();
  await page.reload();
  await expect(
    pluginRow.getByRole("link", { name: "Try in Skill Lab" }),
  ).toHaveCount(0);
  await skillRow.getByRole("button", { name: "Resume" }).click();
  await expect(pluginRow.getByRole("button", { name: "Resume" })).toBeEnabled();
  await pluginRow.getByRole("button", { name: "Resume" }).click();
  await pluginRow.getByRole("link", { name: "Try in Skill Lab" }).click();
  await expect(page.getByLabel("Inspection input")).toHaveValue(sample);
  await page.getByRole("button", { name: "Run inspection" }).click();
  await expect(page.getByRole("main").getByRole("status")).toContainText(
    skill.title + " · Avoid · Line 3 · TODO · 2 found",
  );
});

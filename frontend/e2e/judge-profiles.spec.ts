import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const profiles = "/api/v1/judge-profiles/";

test.skip(
  !key,
  "Requires a seeded workspace key with rubric and grading access.",
);

test("create, revise, pause and evaluate with one offline judge profile", async ({
  page,
  request,
}) => {
  const slug = "report-" + randomUUID();
  const title = "Report " + slug.slice(7);
  const instructions = "Cite one missing assumption and explain its effect.";
  const guidance = "Prioritize the input units.";
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  await page.goto("/judges?new=1");
  const dialog = page.getByRole("dialog");
  await expect(
    page.getByRole("dialog", { name: "Add judge profile" }),
  ).toBeVisible();
  await dialog.getByLabel("Profile name").fill(title);
  await expect(dialog.getByLabel("Identifier")).toHaveValue(slug);
  await dialog.getByLabel("Base judge").selectOption("heuristic");
  await dialog.getByLabel("Scoring mode").selectOption("educational");
  await dialog
    .getByLabel("Instructions")
    .fill("Explain the work in plain language.");
  const creating = page.waitForResponse(
    (reply) =>
      reply.url().endsWith(profiles) && reply.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Create profile" }).click();
  const created = await creating;
  expect(created.status()).toBe(201);
  const profile = await created.json();
  expect(profile.slug).toBe(slug);
  expect(profile.id).toMatch(/^[0-9a-f-]{36}$/i);
  const detail = profiles + profile.id + "/";
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  try {
    expect(profile.base_judge).toBe("heuristic");
    await expect(dialog).toBeHidden();
    const row = page
      .getByRole("list", { name: "Judge profiles" })
      .getByRole("listitem")
      .filter({ hasText: slug });
    const actions = row.getByRole("button", { name: "Actions for " + title });
    const useProfile = row.getByRole("link", {
      name: "Use " + title + " in Judge anything",
    });
    await actions.click();
    await page.getByRole("menuitem", { name: "Edit profile" }).click();
    await expect(dialog.getByLabel("Identifier")).toBeDisabled();
    await expect(dialog.getByLabel("Scoring mode")).toHaveValue("educational");
    await dialog.getByLabel("Scoring mode").selectOption("strict");
    await dialog.getByLabel("Instructions").fill(instructions);
    await dialog.getByRole("button", { name: "Save changes" }).click();
    await expect(row).toContainText("strict");
    await actions.click();
    await page.getByRole("menuitem", { name: "Deactivate" }).click();
    await expect(row).toContainText("Inactive");
    await expect(useProfile).toHaveCount(0);
    await actions.click();
    await page.getByRole("menuitem", { name: "Activate", exact: true }).click();
    await expect(useProfile).toBeVisible();

    const stored = await request.get(detail, { headers });
    expect(stored.status()).toBe(200);
    const saved = await stored.json();
    expect(saved).toMatchObject({
      base_judge: "heuristic",
      mode: "strict",
      instructions,
      is_active: true,
    });
    await useProfile.click();
    const chooser = page.getByLabel("Judge profile", { exact: true });
    await expect(chooser).toHaveValue(profile.id);
    await expect(page.getByText(instructions, { exact: true })).toBeVisible();
    await expect(page.getByLabel("Mode", { exact: true })).toHaveCount(0);
    await expect(page.getByLabel("Consensus")).toHaveCount(0);
    await page
      .getByLabel("Criterion")
      .fill("Does this report explain the inputs?");
    await page
      .getByLabel("Content", { exact: true })
      .fill("We recorded a distance in metres and time in seconds.");
    await page.getByText("Guidance and seed", { exact: true }).click();
    await page.getByLabel("Guidance", { exact: true }).fill(guidance);

    await page.route("**/api/v1/judge/", async (route) => {
      const body = route.request().postDataJSON();
      if (
        body.judge_profile !== saved.id ||
        body.judge_profile_updated_at !== saved.updated_at ||
        body.judges
      ) {
        await route.fulfill({
          status: 400,
          json: { detail: "Expected the saved offline profile." },
        });
        return;
      }
      await route.continue();
    });
    const judging = page.waitForResponse(
      (reply) =>
        reply.url().endsWith("/api/v1/judge/") &&
        reply.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Judge it", exact: true }).click();
    const judged = await judging;
    const input = judged.request().postDataJSON();
    expect(input).toMatchObject({
      judge_profile: profile.id,
      judge_profile_updated_at: saved.updated_at,
      guidance,
    });
    for (const field of ["judges", "mode", "instructions", "strategy"])
      expect(input).not.toHaveProperty(field);
    expect(judged.status()).toBe(200);
    expect((await judged.json()).verdicts).toMatchObject([
      { judge: "heuristic-v1" },
    ]);
    await expect(page.getByText(/One judge responded/)).toBeVisible();

    await chooser.selectOption("");
    await expect(
      page.getByRole("checkbox", { name: /heuristic/ }),
    ).toBeVisible();
    await expect(page.getByLabel("Mode", { exact: true })).toHaveValue(
      "balanced",
    );
    await expect(page.getByLabel("Consensus")).toBeVisible();
    await expect(page.getByText(/One judge responded/)).toHaveCount(0);
  } finally {
    const removed = await request.delete(detail, { headers });
    expect(removed.status()).toBe(204);
  }
});

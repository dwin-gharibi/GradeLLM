import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(!key, "Requires a service key in a disposable workspace.");

test("a template can be edited, previewed and versioned without changing the original", async ({
  page,
}) => {
  await page.addInitScript(
    ({ key, tenant }) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", tenant);
    },
    { key, tenant },
  );
  await page.goto("/rubrics");
  await page.getByRole("button", { name: "New rubric" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: /Research essay/ })
    .click();
  const slug = "writing-" + randomUUID().slice(0, 8);
  await page.getByLabel("Rubric name").fill("Essay " + slug);
  await page.getByLabel("Slug", { exact: true }).fill(slug);
  await page.getByLabel("Criterion name").fill("Reasoning");
  await page.getByLabel("Pass mark (%)").fill("70");
  const details = page.locator("summary").filter({ hasText: "Rubric details" });
  await details.press("Space");
  await expect(page.getByLabel("Pass mark (%)")).toBeHidden();
  await details.press("Enter");
  await expect(page.getByLabel("Pass mark (%)")).toHaveValue("70");
  const criterion = page.getByRole("button", { name: /^Reasoning/ });
  await criterion.press("Space");
  await expect(criterion).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByLabel("Criterion name")).toBeHidden();
  await criterion.press("Enter");
  await expect(criterion).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByLabel("Criterion name")).toHaveValue("Reasoning");
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Reasoning" })).toBeVisible();
  await expect(page.getByText("Pass at 70 pts (70%)")).toBeVisible();
  await page.getByRole("button", { name: "Create rubric" }).click();
  await expect(page.getByText(/Version 1 saved/)).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /^Reasoning/ }).click();
  await page.getByLabel("Criterion name").fill("Reasoning and precision");
  await page.getByRole("button", { name: "Save as v2" }).click();
  await expect(page.getByText(/Version 2 saved/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: /^Reasoning and precision/ }),
  ).toBeVisible();
  await page.getByLabel("Rubric version").selectOption({ label: "Version 1" });
  await page.getByRole("button", { name: /^Reasoning/ }).click();
  await expect(page.getByLabel("Criterion name")).toHaveValue("Reasoning");
  await expect(page.getByRole("button", { name: "Save changes" })).toHaveCount(
    0,
  );
});

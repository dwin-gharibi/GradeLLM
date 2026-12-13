import { expect, test } from "@playwright/test";

test("the public worker directory filters real tasks and reveals evidence and dependencies", async ({
  page,
}) => {
  await page.goto("/capabilities");
  const directory = page.getByRole("region", { name: "Worker directory" });
  const search = directory.getByRole("searchbox", { name: "Search workers" });
  const format = directory.getByLabel("Worker input format");
  const scope = directory.getByLabel("Worker scope");
  const cost = directory.getByLabel("Worker pricing");
  const tasks = directory.getByRole("listitem");
  const previous = directory.getByRole("button", { name: "Previous workers" });
  await expect(previous).toBeDisabled();
  await directory.getByRole("button", { name: "Next workers" }).click();
  await expect(previous).toBeEnabled();

  await format.selectOption("pdf");
  await scope.selectOption("asset");
  await expect(
    directory.getByText("PDF extraction", { exact: true }),
  ).toBeVisible();
  await expect(directory.getByText("Judge panel", { exact: true })).toHaveCount(
    0,
  );
  await search.fill("media.ocr");
  await expect(tasks).toHaveCount(1);
  const ocr = directory.getByRole("button", { name: /Text recognition/ });
  await ocr.press("Enter");
  await expect(ocr).toHaveAttribute("aria-expanded", "true");
  await expect(directory.getByText("media.ocr", { exact: true })).toBeVisible();
  await expect(directory.getByText("ocr.text", { exact: true })).toBeVisible();
  await expect(
    directory.getByText("PDF extraction", { exact: true }),
  ).toBeVisible();
  await ocr.press("Space");
  await expect(ocr).toHaveAttribute("aria-expanded", "false");

  await scope.selectOption("criterion");
  await expect(directory.getByText("No matching workers")).toBeVisible();
  await directory.getByRole("button", { name: "Clear worker filters" }).click();
  await expect(search).toBeFocused();
  await expect(search).toHaveValue("");
  await expect(scope).toHaveValue("");
  await expect(format).toHaveValue("");
  await expect(previous).toBeDisabled();

  await page.setViewportSize({ width: 375, height: 812 });
  await cost.selectOption({ label: "Metered" });
  await scope.selectOption("criterion");
  await search.fill("judge.panel");
  await expect(tasks).toHaveCount(1);
  await directory.getByRole("button", { name: /Judge panel/ }).click();
  await expect(
    directory.getByText("judge.panel", { exact: true }),
  ).toBeVisible();
  await expect(directory.getByText("Dependencies")).toBeVisible();
  expect(
    await directory.evaluate(
      (element) => element.scrollWidth <= element.clientWidth,
    ),
  ).toBe(true);
});

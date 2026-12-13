import { test, expect } from "@playwright/test";

for (const width of [320, 1440]) {
  test(`visitors can adjust scores, review disagreements and open guides at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    const footer = page.getByRole("contentinfo");
    await footer.getByRole("link", { name: "Rubric weights" }).click();
    const weights = page.locator("#rubric-weights");
    await expect(weights).toBeInViewport();
    await weights
      .getByRole("button", { name: /Correctness.*adjust weight/ })
      .click();
    const slider = weights.getByRole("slider", { name: "Correctness weight" });
    await expect(slider).toBeFocused();
    await slider.press("End");
    await expect(weights.locator("output")).toContainText("90 / 100");
    await slider.press("Home");
    const values = await weights
      .getByRole("slider")
      .evaluateAll((els) =>
        els.map((el) => Number((el as HTMLInputElement).value)),
      );
    expect(values[0]).toBe(0);
    expect(values.reduce((a, b) => a + b)).toBe(100);
    await weights.getByRole("button", { name: "Reset weights" }).click();
    await expect(weights.locator("output")).toContainText("92 / 100");
    const review = page.locator("#grade-review");
    for (const [name, detail] of [
      ["Evidence", "One of two tests fails"],
      ["Review", "The instructor awards 5/10"],
      ["Release", "The student sees 5/10"],
      ["Judges", "Two judges, two scores"],
    ]) {
      const control = review.getByRole("button", { name, exact: true });
      await control.click();
      await expect(control).toHaveAttribute("aria-pressed", "true");
      await expect(review.locator("#review-detail")).toContainText(detail);
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await footer.getByRole("link", { name: "Authentication" }).click();
    await expect(page).toHaveURL(/\/docs\/api#authentication$/);
    await expect(page.locator("h2#authentication")).toBeInViewport();
    await page.goto("/signin");
    await expect(page.getByRole("tab", { name: "Password" })).toBeVisible();
    await expect(page.getByText(/Seeded a demo tenant|make seed/)).toHaveCount(
      0,
    );
  });
}

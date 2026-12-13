import { expect, test } from "@playwright/test";

const BOARD = process.env.GRADELLM_E2E_BOARD_TOKEN ?? "";
const PARTICIPANT = process.env.GRADELLM_E2E_PARTICIPANT_TOKEN ?? "";

test.describe("a shared scoreboard", () => {
  test.skip(!BOARD, "set GRADELLM_E2E_BOARD_TOKEN to run these");

  test("opens for someone who is not signed in", async ({ page }) => {
    await page.goto(`/board/${BOARD}`);

    await expect(page.getByRole("table")).toBeVisible({ timeout: 15_000 });
    await expect(page.locator("tbody tr").first()).toBeVisible();
  });

  test("does not put the workspace navigation in front of a visitor", async ({
    page,
  }) => {
    await page.goto(`/board/${BOARD}`);
    await expect(page.getByRole("table")).toBeVisible({ timeout: 15_000 });

    await expect(page.getByRole("link", { name: "Rubrics" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Settings" })).toHaveCount(0);
  });

  test("a rotated or wrong token explains itself rather than hanging", async ({
    page,
  }) => {
    await page.goto("/board/not-a-real-token");

    await expect(
      page.getByText("This board is not available"),
    ).toBeVisible({ timeout: 15_000 });
  });

  test("the ranking is in order", async ({ page }) => {
    await page.goto(`/board/${BOARD}`);
    await expect(page.getByRole("table")).toBeVisible({ timeout: 15_000 });

    const positions = await page
      .locator("tbody tr td:first-child")
      .allInnerTexts();
    const numbers = positions.map((value) => Number(value.trim()));

    expect(numbers).toEqual([...numbers].sort((a, b) => a - b));
  });
});

test.describe("an entrant's own page", () => {
  test.skip(!PARTICIPANT, "set GRADELLM_E2E_PARTICIPANT_TOKEN to run these");

  test("shows their results without a sign-in", async ({ page }) => {
    await page.goto(`/me/${PARTICIPANT}`);

    await expect(page.getByRole("heading", { level: 1 })).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("Your results")).toBeVisible();
  });

  test("a temporary error can be retried with the same link", async ({ page }) => {
    await page.route("**/api/v1/participants/*/", route => route.fulfill({
      status: 503, contentType: "application/json", body: "{}",
    }), { times: 1 });
    await page.goto(`/me/${PARTICIPANT}`);
    await expect(page.getByRole("heading", { name: "Your results could not be loaded" })).toBeVisible();
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByRole("heading", { name: "Your results", exact: true })).toBeVisible();
  });

  test("marks which row on the board is theirs", async ({ page }) => {
    await page.goto(`/me/${PARTICIPANT}`);
    await expect(page.getByRole("table").first()).toBeVisible({
      timeout: 15_000,
    });

    await expect(page.getByText("you", { exact: true }).first()).toBeVisible();
  });

  test("a withdrawn link says so instead of showing an empty page", async ({
    page,
  }) => {
    await page.goto("/me/not-a-real-token");

    await expect(
      page.getByText("This link no longer works"),
    ).toBeVisible({ timeout: 15_000 });
  });
});

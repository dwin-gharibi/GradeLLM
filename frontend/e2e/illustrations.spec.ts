import { test, expect } from "@playwright/test";

test("the grading overview animates independently and opens a particular block", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  const board = page.getByRole("group", {
    name: "Explore the grading process",
  });
  const judge = board.locator('[data-part="judge"]');
  const points = judge.locator("[data-piece-id]");
  await expect(points).toHaveCount(10);
  const sample = () =>
    points.evaluateAll((items) =>
      items.map((el) => el.getBoundingClientRect().y),
    );
  await expect(
    board.getByRole("button", { name: "Pause animation" }),
  ).toHaveCount(0);
  const first = await sample();
  await expect
    .poll(
      async () =>
        (await sample()).filter((y, i) => Math.abs(y - first[i]) > 1).length,
    )
    .toBeGreaterThan(1);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect
    .poll(() =>
      judge.evaluate((el) =>
        el
          .getAnimations({ subtree: true })
          .some((a) => a.playState === "running"),
      ),
    )
    .toBe(false);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const opener = board.getByRole("button", { name: "Explore AI judge" });
  await expect(opener).toBeEnabled();
  await opener.hover();
  await expect(judge.locator("[data-inspecting]")).toHaveCount(1);
  await opener.click();
  const dialog = page.getByRole("dialog");
  const part = dialog.getByLabel("Inspect an illustration part");
  await expect(part).not.toHaveValue("");
  await part.selectOption("Reasoning");
  await expect(dialog.locator("[data-inspecting]")).toHaveAttribute(
    "data-piece-id",
    "Reasoning",
  );
  await dialog.getByRole("button", { name: "Next part" }).click();
  await expect(part).not.toHaveValue("Reasoning");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
});

test("workspace drawings move without hover and stay inside their header", async ({
  page,
}) => {
  const key = process.env.GRADELLM_E2E_KEY ?? "";
  test.skip(!key, "Requires seeded workspace");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.addInitScript((token) => {
    localStorage.setItem("gradellm.token", token);
    localStorage.setItem("gradellm.tenant", "demo");
    localStorage.setItem(
      "gradellm:appearance",
      JSON.stringify({
        density: "comfortable",
        icons: "outline",
        accent: "blue",
        depth: "flat",
        illustrations: "simple",
        motion: "system",
      }),
    );
  }, key);
  await page.goto("/");
  const desk = page.getByRole("group", { name: "Workspace shortcuts" });
  await expect(desk).toBeVisible();
  await expect
    .poll(() =>
      desk.evaluate(
        (el) =>
          el
            .getAnimations({ subtree: true })
            .filter(
              (a) =>
                a.playState === "running" &&
                a.effect?.getTiming().iterations === Infinity,
            ).length,
      ),
    )
    .toBeGreaterThan(6);
  const rubrics = desk.getByRole("link", { name: "Edit rubrics" });
  const cup = await rubrics.locator(":scope > path").boundingBox();
  expect(cup).not.toBeNull();
  await page.mouse.move(cup!.x + cup!.width / 2, cup!.y + cup!.height * 0.75);
  await expect(desk.locator(".desk-hint")).toContainText("Edit rubrics");
  await rubrics.press("ArrowRight");
  await expect(desk.getByRole("link", { name: "Open learners" })).toBeFocused();
  await expect(desk.locator(".desk-hint")).toContainText("Open learners");
  await page.keyboard.press("End");
  await expect(
    desk.getByRole("link", { name: "Inspect grading runs" }),
  ).toBeFocused();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect
    .poll(() =>
      desk.evaluate(
        (el) =>
          el
            .getAnimations({ subtree: true })
            .filter((animation) => animation.playState === "running").length,
      ),
    )
    .toBe(0);
  await page.keyboard.press("Home");
  await expect(rubrics).toBeFocused();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/audit");
  const stage = page.locator(".scene-header");
  await expect(stage).toBeVisible();
  for (const width of [1320, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await expect
      .poll(() =>
        stage.evaluate((el) => {
          const header = el.getBoundingClientRect();
          const object = el
            .querySelector(".piece-1>svg")!
            .getBoundingClientRect();
          return (
            object.width >= 195 &&
            object.top >= header.top &&
            object.bottom <= header.bottom
          );
        }),
      )
      .toBe(true);
  }
  const opener = stage.getByRole("button", { name: /Open illustrated guide/ });
  await opener.press("End");
  const part = opener.locator("[data-inspecting]");
  await expect(part).toHaveAttribute("data-piece-id", "Recorded action");
  await expect(opener.locator(".scene-tip")).toHaveText("Recorded action");
  await opener.press("ArrowLeft");
  await expect(part).toHaveAttribute("data-piece-id", "Record details");
  await opener.press("Enter");
  const guide = page.getByRole("dialog");
  await expect(guide.getByLabel("Inspect an illustration part")).toHaveValue(
    "Record details",
  );
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
});

test("keyboard inspection opens the chosen part on the landing page and in a guide", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const [path, target, artwork] of [
    [
      "/",
      '.grading-board [data-target="judge"]',
      '.grading-board [data-part="judge"]',
    ],
    ["/docs/system-design", ".mini-scene .piece-1", ".mini-scene .piece-1"],
  ]) {
    await page.goto(path);
    const opener = page.locator(target).first();
    const pieces = page.locator(artwork).first().locator("[data-piece-id]");
    await expect(opener).toBeEnabled();
    await opener.press("End");
    const selected = await pieces.last().getAttribute("data-piece-id");
    expect(selected).toBeTruthy();
    await expect(pieces.last()).toHaveAttribute("data-inspecting", "");
    await opener.press("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("Inspect an illustration part")).toHaveValue(
      selected!,
    );
    await page.keyboard.press("Escape");
    await expect(opener).toBeFocused();
  }
});

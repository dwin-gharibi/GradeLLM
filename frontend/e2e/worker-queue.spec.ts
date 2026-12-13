import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(!key, "Requires a seeded workspace with run access.");

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
});

test("the queue reads active runs with a single filter and pages the result", async ({
  page,
}) => {
  const separateStatuses: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith("/runs/") && url.searchParams.has("status")) {
      separateStatuses.push(url.searchParams.get("status")!);
    }
  });
  const reading = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname.endsWith("/api/v1/runs/") &&
      url.searchParams.get("active") === "true"
    );
  });
  await page.goto("/queue");
  const response = await reading;
  expect(response.status()).toBe(200);
  const params = new URL(response.url()).searchParams;
  expect(params.get("ordering")).toBe("created_at");
  expect(params.get("page_size")).toBe("100");
  const data = await response.json();
  expect(
    data.results.every((row: { status: string }) =>
      ["pending", "detecting", "running", "aggregating"].includes(row.status),
    ),
  ).toBe(true);
  await expect(page.getByRole("heading", { name: /^In flight/ })).toContainText(
    String(data.count),
  );
  expect(separateStatuses).toEqual([]);
});

test("the queue distinguishes unavailable, stale and empty snapshots", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  const id = "eab83e2f-6ff9-4326-ac82-bb8c74c17f72";
  const record = {
    id,
    assignment_title: "Review the fixtures",
    status: "running",
    grade: null,
    started_at: null,
    duration_ms: null,
    created_at: new Date().toISOString(),
    progress: { ratio: 0.25, done: 1, total: 4 },
  };
  let mode: "failure" | "active" | "empty" = "failure";
  await page.route(
    (url) =>
      url.pathname.endsWith("/api/v1/runs/") && url.searchParams.has("active"),
    async (route) => {
      if (mode === "failure")
        return route.fulfill({
          status: 503,
          json: { detail: "Queue temporarily unavailable" },
        });
      const results = mode === "active" ? [record] : [];
      return route.fulfill({
        json: { count: results.length, next: null, previous: null, results },
      });
    },
  );
  await page.route("**/api/v1/runs/" + id + "/steps/", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.goto("/queue");
  await page.getByLabel("Refresh active runs").selectOption("0");
  const refresh = page.getByRole("button", { name: "Refresh", exact: true });
  const empty = page.getByText("No runs queued or in progress.");
  const active = page.getByRole("list", { name: "Active runs" });
  await expect(page.getByText("Couldn’t load active runs")).toBeVisible();
  await expect(empty).toHaveCount(0);

  mode = "active";
  await refresh.click();
  await expect(active).toContainText("Review the fixtures");
  await expect(active.getByRole("progressbar")).toHaveAttribute("value", "1");
  mode = "failure";
  await refresh.click();
  await expect(page.getByText("Couldn’t refresh active runs")).toBeVisible();
  await expect(active).toContainText("Review the fixtures");
  await expect(empty).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);

  mode = "empty";
  await refresh.click();
  await expect(empty).toBeVisible();
  await expect(active).toHaveCount(0);
  await expect(page.getByText("Couldn’t refresh active runs")).toHaveCount(0);
});

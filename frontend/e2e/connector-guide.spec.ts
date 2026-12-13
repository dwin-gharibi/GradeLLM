import { expect, test } from "@playwright/test";

const token = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
test.skip(
  !token,
  "Requires a seeded workspace with integration management access.",
);

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([key, slug]) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", slug);
    },
    [token, tenant],
  );
});

test("a setup guide returns to the exact connector without opening the editor", async ({
  page,
}) => {
  const path = "/integrations?view=catalog&connector=gitlab";
  await page.goto(path);
  const search = page.getByRole("searchbox", { name: "Search connectors" });
  await expect(search).toHaveValue("gitlab");
  const result = page.getByRole("main").getByRole("article");
  await expect(result).toHaveCount(1);
  await expect(result.getByText("Fields", { exact: true })).toBeVisible();
  const guide = result.getByRole("link", {
    name: "Setup guide for GitLab",
    exact: true,
  });
  await expect(guide).toHaveAttribute(
    "href",
    "/docs/connectors?connector=gitlab",
  );
  await guide.click();
  const directory = page.getByRole("group", { name: "Available connectors" });
  await expect(
    directory.getByRole("button", { name: "GitLab", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await page
    .getByRole("link", { name: /connection catalog for GitLab/i })
    .click();
  await expect(page).toHaveURL(new URL(path, page.url()).href);
  await expect(search).toHaveValue("gitlab");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page
    .getByRole("button", { name: "Add connection", exact: true })
    .click();
  const editor = page.getByRole("dialog");
  await expect(editor.getByLabel("Platform")).toHaveValue("gitlab");
  await editor.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(search).toHaveValue("");
  await expect(page).toHaveURL(
    new URL("/integrations?view=catalog", page.url()).href,
  );
  await expect(
    page.getByRole("button", { name: "Connect GitHub", exact: true }),
  ).toBeVisible();
});

test("an unavailable connector never selects a partial name", async ({
  page,
}) => {
  await page.goto("/integrations?view=catalog&connector=gith");
  await expect(
    page.getByText(/This connector isn’t installed here/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Add connection", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("searchbox", { name: "Search connectors" })
    .fill("GitHub");
  await page
    .getByRole("button", { name: "Connect GitHub", exact: true })
    .click();
  await expect(page.getByRole("dialog").getByLabel("Platform")).toHaveValue(
    "github",
  );
});

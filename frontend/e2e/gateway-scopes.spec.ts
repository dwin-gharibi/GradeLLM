import { expect, test } from "@playwright/test";

const token = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";
const keys = "/api/v1/spend/keys/";

test.skip(!token, "Requires a seeded service key with key management access.");

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([key, workspace]) => {
      localStorage.setItem("gradellm.token", key);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [token, tenant],
  );
});

test("a new gateway key receives only the selected grant and retains it after a limit change", async ({
  page,
  request,
}) => {
  await page.goto("/settings/gateway#keys");
  await page.getByRole("button", { name: "New key", exact: true }).click();
  const form = page.getByRole("dialog", { name: "New key" });
  const permissions = form.getByRole("group", { name: /API permissions/ });
  const execute = permissions.getByRole("checkbox", { name: /run\.execute/ });
  await expect(execute).toBeVisible();
  await expect(
    permissions.getByRole("checkbox", { checked: true }),
  ).toHaveCount(0);
  await expect(permissions.getByText("Full workspace access")).toHaveCount(0);
  const name = "scoped-" + Date.now().toString(36);
  await form.getByLabel("Name", { exact: true }).fill(name);
  await execute.check();
  await form.getByRole("checkbox", { name: "local", exact: true }).check();
  const creation = page.waitForResponse(
    (reply) =>
      reply.url().endsWith(keys) && reply.request().method() === "POST",
  );
  await form.getByRole("button", { name: "Create" }).click();
  const created = await creation;
  expect(created.status()).toBe(201);
  const { key, secret } = await created.json();
  const detail = keys + key.id + "/";
  try {
    expect(key.scopes).toEqual(["run.execute"]);
    expect(key.allowed_model_groups).toEqual(["local"]);
    const headers = { Authorization: "Bearer " + secret, "X-Tenant": tenant };
    const identity = await request.get("/api/v1/me/", { headers });
    expect(identity.status()).toBe(200);
    expect((await identity.json()).permissions).toEqual(["run.execute"]);
    const runs = await request.get("/api/v1/runs/", { headers });
    expect(runs.status()).toBe(403);

    await page.getByRole("button", { name: "I have copied it" }).click();
    await page.getByRole("button", { name: "Actions for " + name }).click();
    await page.getByRole("menuitem", { name: "Edit limits" }).click();
    const edit = page.getByRole("dialog", { name: "Edit limits" });
    await expect(
      edit.getByRole("group", { name: /API permissions/ }),
    ).toHaveCount(0);
    await edit.getByLabel("Budget (USD)").fill("2.00");
    const update = page.waitForResponse(
      (reply) =>
        reply.url().endsWith(detail) && reply.request().method() === "PATCH",
    );
    await edit.getByRole("button", { name: "Save changes" }).click();
    const updated = await update;
    expect(updated.status()).toBe(200);
    expect(updated.request().postDataJSON()).not.toHaveProperty("scopes");
    expect((await updated.json()).scopes).toEqual(["run.execute"]);
  } finally {
    const revoked = await request.delete(detail, {
      headers: { Authorization: "Bearer " + token, "X-Tenant": tenant },
    });
    expect(revoked.status()).toBe(204);
  }
});

test("an operator can select only permissions they hold", async ({ page }) => {
  await page.route("**/api/v1/me/", async (route) => {
    const response = await route.fetch();
    const permissions = ["tenant.manage", "analytics.read", "run.execute"];
    await route.fulfill({
      response,
      json: { ...(await response.json()), permissions, scopes: permissions },
    });
  });
  await page.goto("/settings/gateway#keys");
  await page.getByRole("button", { name: "New key", exact: true }).click();
  const permissions = page.getByRole("group", { name: /API permissions/ });
  await expect(permissions.getByRole("checkbox")).toHaveCount(3);
  await expect(
    permissions.getByRole("checkbox", { name: /run\.execute/ }),
  ).toBeVisible();
  await expect(permissions.getByText("run.override")).toHaveCount(0);
  await expect(permissions.getByText("submission.write")).toHaveCount(0);
});

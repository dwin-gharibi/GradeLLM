import { expect, test } from "@playwright/test";

test.use({ trace: "off", screenshot: "off", video: "off" });
test.skip(
  process.env.GRADELLM_LIVE_S3_INTAKE !== "1",
  "Opt in with a separate, read-only S3 source and a disposable workspace",
);

test("collect a course folder, grade it on a worker and download the archive", async ({
  page,
  request,
  baseURL,
}) => {
  test.setTimeout(120_000);
  function required(name: string) {
    const value = process.env[name];
    if (!value) throw new Error("Missing " + name);
    return value;
  }
  const tenant = required("GRADELLM_E2E_TENANT");
  const key = required("GRADELLM_E2E_KEY");
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  const label = "Practice inbox " + Date.now();
  const api = "/api/v1/";
  const runs = async () => {
    const response = await request.get(api + "runs/", { headers });
    expect(response.status()).toBe(200);
    return (await response.json()).results as { id: string; status: string }[];
  };
  expect((await runs()).length, "Use an empty practice workspace").toBe(0);
  await page.goto("/signin");
  expect(new URL(page.url()).origin).toBe(new URL(baseURL!).origin);
  await page.evaluate(
    ([token, slug]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", slug);
    },
    [key, tenant],
  );
  await page.goto("/integrations");
  await page.getByRole("button", { name: "Add connection" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Platform").selectOption("s3");
  await dialog.getByLabel("Label", { exact: true }).fill(label);
  await dialog
    .getByLabel("Source bucket")
    .fill(required("GRADELLM_TEST_SOURCE_BUCKET"));
  await dialog.getByLabel("Folder prefix").fill("answers/");
  await dialog.getByLabel("Region").fill("us-east-1");
  await dialog
    .getByLabel("S3 API endpoint")
    .fill(required("GRADELLM_TEST_SOURCE_ENDPOINT"));
  await dialog.getByLabel("Default assignment").selectOption("lab");
  await dialog
    .getByLabel("Access key ID")
    .fill(required("GRADELLM_TEST_SOURCE_ID"));
  await dialog
    .getByLabel("Secret access key")
    .fill(required("GRADELLM_TEST_SOURCE_SECRET"));
  const stored = page.waitForResponse(
    (res) =>
      res.url().endsWith("/connections/") && res.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  const response = await stored;
  expect(response.status()).toBe(201);
  const connection = await response.json();
  try {
    expect("credentials" in connection).toBe(false);
    const card = page.locator("section", { hasText: label }).first();
    await card.getByRole("button", { name: "Check source" }).click();
    await expect(card.getByText(/1 ready to import/)).toBeVisible({
      timeout: 30000,
    });
    expect((await runs()).length).toBe(0);
    await card.getByRole("button", { name: "Actions for " + label }).click();
    await page.getByRole("menuitem", { name: "Sync now" }).click();
    await expect
      .poll(async () => (await runs()).map((run) => run.status), {
        timeout: 60000,
      })
      .toEqual([expect.stringMatching(/^(completed|needs_review)$/)]);
    const [run] = await runs();
    await page.goto("/runs/" + run.id);
    await expect(page.locator("main h1")).toContainText("team-1");
    const create = await request.post(api + "export-jobs/", {
      headers,
      data: { run_ids: [run.id], formats: ["run.json"] },
    });
    expect(create.status()).toBe(202);
    const path = api + "export-jobs/" + (await create.json()).id + "/";
    await expect
      .poll(
        async () =>
          (await (await request.get(path, { headers })).json()).status,
        { timeout: 20000 },
      )
      .toBe("ready");
    const link = await (await request.get(path + "link/", { headers })).json();
    const archive = await request.get(new URL(link.url, baseURL).pathname, {
      maxRedirects: 0,
    });
    expect(archive.status()).toBe(200);
    const bytes = await archive.body();
    expect(bytes.readUInt32LE(0)).toBe(0x04034b50);
    expect(bytes.includes(Buffer.from("manifest.json"))).toBe(true);
  } finally {
    const cleanup = await request.delete(
      api + "connections/" + connection.id + "/",
      { headers },
    );
    expect(cleanup.ok()).toBe(true);
  }
});

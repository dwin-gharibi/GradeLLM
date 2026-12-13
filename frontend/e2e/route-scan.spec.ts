import { readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY;
const board = process.env.GRADELLM_E2E_BOARD_TOKEN;
const participant = process.env.GRADELLM_E2E_PARTICIPANT_TOKEN;
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";

test.skip(
  process.env.GRADELLM_E2E_SCAN !== "1",
  "Opt in to the full console and guide scan",
);
test.use({ trace: "off", screenshot: "off" });

function pages(dir: string, prefix = ""): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((item) => {
    if (item.isDirectory()) {
      const path = item.name.startsWith("(")
        ? prefix
        : prefix + "/" + item.name;
      return pages(join(dir, item.name), path);
    }
    return item.name === "page.tsx" ? [prefix || "/"] : [];
  });
}

test("every page loads at desktop and phone widths and guide links resolve", async ({
  page,
  request,
}, info) => {
  test.setTimeout(360_000);
  if (!key || !board || !participant)
    throw new Error(
      "Supply the workspace key and both share tokens for the route scan.",
    );
  const paths = pages(join(process.cwd(), "src/app"));
  const headers = { Authorization: "Bearer " + key, "X-Tenant": tenant };
  const routes = new Map<string, string>([
    ["/board/[token]", "/board/" + board],
    ["/me/[token]", "/me/" + participant],
  ]);
  for (const kind of ["runs", "assignments", "learners"]) {
    const response = await request.get("/api/v1/" + kind + "/?page_size=1", {
      headers,
    });
    expect(response.status()).toBe(200);
    const record = (await response.json()).results[0];
    expect(record, "Expected an existing record for " + kind).toBeTruthy();
    routes.set("/" + kind + "/[id]", "/" + kind + "/" + record.id);
  }
  const issues: string[] = [];
  const checked: string[] = [];
  const links = new Set<string>();
  const anchors = new Map<string, Set<string>>();
  let current = "";
  page.on("pageerror", (error) => issues.push(current + " JS " + error.name));
  page.on("response", (response) => {
    if (response.status() >= 400)
      issues.push(
        current +
          " HTTP " +
          response.status() +
          " " +
          response.request().resourceType(),
      );
  });
  async function visit(path: string) {
    current = path;
    const target = routes.get(path) ?? path;
    if (target.includes("[")) throw new Error("Provide real data for " + path);
    await page.setViewportSize({ width: 1280, height: 850 });
    await page.goto(target, { waitUntil: "domcontentloaded" });
    await expect(page.locator("h1").first(), path).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => true));
    await page
      .waitForLoadState("networkidle", { timeout: 5000 })
      .catch(() => issues.push(path + " did not settle"));
    const destination = new URL(page.url()).pathname;
    if (
      destination !== target &&
      !(path === "/signin/tenant" && destination === "/signin")
    )
      issues.push(path + " unexpectedly redirected");
    const doc = await page.evaluate(() => ({
      links: Array.from(
        document.querySelectorAll<HTMLAnchorElement>('a[href^="/docs"]'),
        (a) => a.pathname + a.hash,
      ),
      ids: Array.from(document.querySelectorAll("[id]"), (e) => e.id),
    }));
    anchors.set(path, new Set(doc.ids));
    doc.links.forEach((h) => links.add(h));
    for (const width of [1280, 375]) {
      if (width === 375) await page.setViewportSize({ width, height: 785 });
      await page.evaluate(
        () =>
          new Promise<void>((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      const state = await page.evaluate(() => ({
        width: document.documentElement.scrollWidth,
        broken: Array.from(document.images).filter(
          (i) => i.complete && i.src && !i.naturalWidth,
        ).length,
        error: Array.from(document.querySelectorAll('[role="alert"]')).some(
          (e) =>
            /server error|could not be loaded|unable to connect|failed to fetch|could not reach/i.test(
              e.textContent ?? "",
            ),
        ),
      }));
      if (state.width > width + 1)
        issues.push(path + " overflows at " + width + "px");
      if (state.broken) issues.push(path + " broken image at " + width + "px");
      if (state.error) issues.push(path + " error alert at " + width + "px");
    }
    checked.push(path);
  }
  const anonymous = (path: string) =>
    path === "/" || /^\/(signin|board|me)(\/|$)/.test(path);
  for (const path of paths.filter(anonymous))
    await test.step("Public " + path, () => visit(path));
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
  for (const path of paths.filter((p) => p === "/" || !anonymous(p)))
    await test.step("Workspace " + path, () => visit(path));
  for (const href of links) {
    const [path, anchor] = href.split("#");
    if (
      !anchors.has(path) ||
      (anchor && !anchors.get(path)?.has(decodeURIComponent(anchor)))
    )
      issues.push("Broken guide link " + href);
  }
  await info.attach("route-check.json", {
    contentType: "application/json",
    body: JSON.stringify({ checked, links: [...links], issues }),
  });
  console.log(
    new Set(checked).size,
    "routes,",
    links.size,
    "guide destinations",
  );
  expect(issues).toEqual([]);
});

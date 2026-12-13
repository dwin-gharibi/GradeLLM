import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const KEY = process.env.GRADELLM_KEY;
const tenant = process.env.GALLERY_TENANT;
if (!KEY || !tenant) throw new Error("Set GRADELLM_KEY and GALLERY_TENANT.");
const BASE = new URL(process.env.BASE_URL || "http://127.0.0.1:3000").origin;
const OUT = process.env.OUT_DIR || path.resolve("test-results/panels");

fs.mkdirSync(OUT, { recursive: true });

const ROUTES = process.env.ROUTES
  ? JSON.parse(process.env.ROUTES).map((r) => ({
      ...r,
      proof: new RegExp(r.proof),
    }))
  : [
      {
        name: "submissions",
        url: "/submissions",
        proof: /observation|Files|Runs/,
      },
      { name: "learners", url: "/learners", proof: /Learners/ },
      {
        name: "queue",
        url: "/queue",
        proof: /Worker queue|Queue and operations/i,
      },
      { name: "integrity", url: "/integrity", proof: /Academic integrity/ },
      { name: "compare", url: "/compare", proof: /Compare two runs/ },
      { name: "search", url: "/search?q=integrity", proof: /Search/ },
      { name: "settings", url: "/settings", proof: /Settings/ },
      {
        name: "settings-assignments",
        url: "/assignments",
        proof: /Assignments/,
      },
      { name: "settings-rubrics", url: "/rubrics", proof: /Rubrics/ },
      {
        name: "settings-rules",
        url: "/settings/rules",
        proof: /Rules|Rule sets/i,
      },
    ];

const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
});
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  deviceScaleFactor: 2,
});
const page = await context.newPage();

const problems = [];
page.on("pageerror", (error) =>
  problems.push(`page error: ${String(error).slice(0, 240)}`),
);
page.on("response", (response) => {
  const url = response.url();
  if (url.includes("/api/v1/") && response.status() >= 400) {
    problems.push(`${response.status()} ${new URL(url).pathname}`);
  }
});

await page.goto(`${BASE}/signin`, { waitUntil: "domcontentloaded" });
await page.evaluate(
  ([key, workspace, origin]) => {
    if (location.origin !== origin) throw new Error("Unexpected login origin.");
    localStorage.setItem("gradellm.token", key);
    localStorage.setItem("gradellm.tenant", workspace);
    localStorage.setItem("gradellm:theme", "light");
  },
  [KEY, tenant, BASE],
);

let failed = false;
for (const route of ROUTES) {
  if (!/^[\w-]+$/.test(route.name) || new URL(route.url, BASE).origin !== BASE)
    throw new Error("Invalid panel name or route.");
  problems.length = 0;
  await page.goto(`${BASE}${route.url}`, { waitUntil: "networkidle" });
  await page.waitForTimeout(2500);
  await page.screenshot({
    path: path.join(OUT, `${route.name}.png`),
    fullPage: true,
  });

  const heading = await page
    .locator("h1")
    .first()
    .innerText()
    .catch(() => "(no h1)");
  const body = await page
    .locator("main")
    .innerText()
    .catch(() => "");
  const hasAlert = /Request failed|failed to fetch|Something went wrong/i.test(
    body,
  );
  const proven = route.proof.test(body);

  const ok = proven && !hasAlert && problems.length === 0;
  if (!ok) failed = true;

  console.log(
    [
      ok ? "OK  " : "FAIL",
      route.url.padEnd(26),
      `h1=${JSON.stringify(heading)}`,
      problems.length ? `| problems: ${problems.slice(0, 3).join("; ")}` : "",
    ].join(" "),
  );
}

await browser.close();
process.exit(failed ? 1 : 0);

import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const KEY = process.env.GRADELLM_KEY ?? "";
if (!KEY) {
  console.error(
    "Set GRADELLM_KEY to a service-account key (seed_demo prints one).",
  );
  process.exit(2);
}

const BASE = new URL(process.env.BASE_URL ?? "http://127.0.0.1:3000").origin;
const OUT =
  process.env.OUT_DIR ??
  fileURLToPath(new URL("../test-results/routes/", import.meta.url));
const THEME = process.env.THEME || "light";

const ROUTES = (
  process.env.ROUTES ??
  [
    "/",
    "/runs",
    "/review",
    "/queue",
    "/submissions",
    "/learners",
    "/compare",
    "/integrity",
    "/evidence",
    "/judges",
    "/search",
    "/exports",
    "/integrations",
    "/assignments",
    "/rubrics",
    "/settings",
    "/settings/configuration",
    "/settings/gateway",
    "/settings/rubrics",
    "/settings/graders",
    "/settings/tests",
    "/judge",
    "/audit",
    "/capabilities",
  ].join(",")
).split(",");

fs.mkdirSync(OUT, { recursive: true });

function findChromium() {
  if (process.env.CHROMIUM_PATH) return process.env.CHROMIUM_PATH;
  for (const root of [
    "/opt/pw-browsers",
    process.env.PLAYWRIGHT_BROWSERS_PATH,
  ]) {
    if (!root || !fs.existsSync(root)) continue;
    for (const entry of fs.readdirSync(root).sort().reverse()) {
      if (!entry.startsWith("chromium") || entry.includes("headless")) continue;
      const candidate = path.join(root, entry, "chrome-linux", "chrome");
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return undefined;
}

const browser = await chromium.launch({ executablePath: findChromium() });
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: 2,
  colorScheme: THEME === "dark" ? "dark" : "light",
  reducedMotion: "reduce",
});
const page = await context.newPage();

let failed = false;
page.on("pageerror", (error) => {
  failed = true;
  console.error("  page error:", String(error).slice(0, 200));
});

await page.goto(`${BASE}/signin`, { waitUntil: "domcontentloaded" });
await page.evaluate(
  ([key, theme, tenant, origin]) => {
    if (location.origin !== origin) throw new Error("Unexpected login origin.");
    localStorage.setItem("gradellm.token", key);
    localStorage.setItem("gradellm.tenant", tenant);
    localStorage.setItem("gradellm:theme", theme);
  },
  [KEY, THEME, process.env.GALLERY_TENANT || "demo", BASE],
);

for (const route of ROUTES) {
  if (!/^\/[\w/-]*$/.test(route) || route.startsWith("//"))
    throw new Error("Only local route paths can be captured.");
  const name =
    route === "/" ? "dashboard" : route.replace(/^\//, "").replace(/\//g, "-");
  await page.goto(`${BASE}${route}`, { waitUntil: "networkidle" });
  await page.waitForTimeout(900);

  const file = path.join(OUT, `${name}${THEME === "dark" ? "-dark" : ""}.png`);
  await page.screenshot({ path: file });

  const heading = await page
    .locator("h1")
    .first()
    .innerText()
    .catch(() => "?");
  console.log(
    `${route.padEnd(16)} ${heading.slice(0, 40).padEnd(42)} ${path.basename(file)}`,
  );
}

await browser.close();
process.exit(failed ? 1 : 0);

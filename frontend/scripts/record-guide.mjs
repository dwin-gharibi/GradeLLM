import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const url = process.env.BASE_URL || "http://127.0.0.1:3000";
const out = process.env.OUT_DIR || path.resolve("guide-frames");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
});
const page = await browser.newPage({
  viewport: { width: 1120, height: 840 },
  deviceScaleFactor: 1,
  colorScheme: "light",
  reducedMotion: "reduce",
  locale: "en-US",
});

function showPointer() {
  const dot = document.createElement("span");
  dot.setAttribute("aria-hidden", "true");
  dot.style.cssText = `
    position: fixed; pointer-events: none; z-index: 2147483647;
    left: -30px; top: -30px; transform: translate(-50%, -50%);
    width: 13px; height: 13px; border-radius: 50%;
    background: #155bd5; border: 2px solid white;
  `;
  document.body.append(dot);
  for (const event of ["pointermove", "pointerdown", "pointerup"]) {
    document.addEventListener(event, (e) => {
      dot.style.left = e.clientX + "px";
      dot.style.top = e.clientY + "px";
      dot.style.boxShadow = e.buttons
        ? "0 0 0 8px #155bd540"
        : "0 0 0 3px #155bd522";
    });
  }
}

async function record(name, section, perform) {
  const folder = path.join(out, name);
  await mkdir(folder, { recursive: true });
  await page.mouse.move(0, 0);
  await section.evaluate(async (element) => {
    element.scrollIntoView({ block: "center", behavior: "instant" });
    await Promise.all([...element.querySelectorAll("img")].map((i) => i.decode()));
    await document.fonts.ready;
  });
  const durations = [];
  const frame = async (ms) => {
    const number = String(durations.length).padStart(3, "0");
    await section.screenshot({
      path: path.join(folder, `frame-${number}.png`),
      animations: "disabled",
      caret: "hide",
    });
    durations.push(ms);
  };
  let last;
  const move = async (x, y, steps = 1) => {
    for (let i = 1; i <= steps; i++) {
      const t = (1 - Math.cos((i * Math.PI) / steps)) / 2;
      const [a, b] = last ?? [x, y];
      await page.mouse.move(a + (x - a) * t, b + (y - b) * t);
      await frame(i === steps ? 150 : 90);
    }
    last = [x, y];
  };
  const click = async (button, steps, hold) => {
    const box = await button.boundingBox();
    await move(box.x + box.width * 0.73, box.y + box.height * 0.82, steps);
    await page.mouse.down();
    await frame(100);
    await page.mouse.up();
    await frame(hold);
  };
  await frame(1000);
  await perform({ move, click, frame });
  await writeFile(path.join(folder, "durations.json"), JSON.stringify(durations));
  console.log(`${name}: ${durations.length} frames`);
}

try {
  await page.addInitScript(() => localStorage.setItem("gradellm:theme", "light"));
  await page.goto(url, { waitUntil: "networkidle", timeout: 55000 });
  await page.locator('html[data-theme="light"]').waitFor();
  await page.evaluate(showPointer);

  const connections = page.locator("#integrations");
  await record("connectors", connections, async ({ click }) => {
    const source = connections.getByRole("group", { name: "Submission source" });
    const result = connections.getByRole("group", { name: "Result destination" });
    for (const [group, name, steps, route, hold] of [
      [source, "Moodle", 1, "Moodle · Gradebook", 1350],
      [result, "Sheets", 4, "Moodle · Sheets", 1350],
      [result, "Gradebook", 3, "Moodle · Gradebook", 650],
      [source, "Figma", 4, "Figma · Review queue", 1550],
    ]) {
      await click(group.getByRole("button", { name, exact: true }), steps, hold);
      await connections.getByText(route, { exact: true }).waitFor();
    }
  });

  const rubric = page.locator("#rubric-weights");
  await record("rubric-weights", rubric, async ({ move, click, frame }) => {
    for (const [name, target, steps] of [
      ["Correctness weight", 82, 1],
      ["Efficiency weight", 70, 2],
    ]) {
      const slider = rubric.getByRole("slider", { name, exact: true });
      const box = await slider.boundingBox();
      const x = (n) => box.x + 8 + ((box.width - 16) * n) / 100;
      const y = box.y + box.height / 2;
      await move(x(Number(await slider.inputValue())), y, steps);
      await page.mouse.down();
      await frame(120);
      await move(x(target), y, 5);
      await page.mouse.up();
      assert(Math.abs(Number(await slider.inputValue()) - target) <= 1);
      await frame(1250);
    }
    await click(rubric.getByRole("button", { name: "Reset weights" }), 2, 600);
    await rubric.getByText("92 / 100", { exact: true }).waitFor();
  });
} finally {
  await browser.close();
}

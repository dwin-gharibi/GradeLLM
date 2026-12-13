import { expect, test as base } from "@playwright/test";

const key = process.env.GRADELLM_E2E_KEY ?? "";
const tenant = process.env.GRADELLM_E2E_TENANT ?? "demo";

const test = base.extend({
  browser: async ({ playwright, launchOptions }, provide) => {
    const browser = await playwright.chromium.launch({
      ...launchOptions,
      args: [
        ...(launchOptions.args ?? []),
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
      ],
    });
    try {
      await provide(browser);
    } finally {
      await browser.close();
    }
  },
});

test.use({ permissions: ["microphone"] });
test.skip(!key, "Requires a seeded grading workspace");
test.skip(
  ({ browserName }) => browserName !== "chromium",
  "Uses Chromium's synthetic microphone",
);

test.beforeEach(async ({ page }) => {
  await page.addInitScript(
    ([token, workspace]) => {
      localStorage.setItem("gradellm.token", token);
      localStorage.setItem("gradellm.tenant", workspace);
    },
    [key, tenant],
  );
});

test("record, cancel, replay and inspect a local WAV without contacting a judge", async ({
  page,
}) => {
  const uploads: string[] = [];
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      /\/(judge|inspect)\/$/.test(request.url())
    )
      uploads.push(new URL(request.url()).pathname);
  });
  await page.addInitScript(() => {
    const tracks: MediaStreamTrack[] = [];
    Object.defineProperty(window, "voiceTracks", { value: tracks });
    const devices = navigator.mediaDevices;
    const capture = devices.getUserMedia.bind(devices);
    devices.getUserMedia = async (constraints) => {
      const stream = await capture(constraints);
      tracks.push(...stream.getTracks());
      return stream;
    };
  });
  const trackStates = () =>
    page.evaluate(() =>
      (
        window as unknown as { voiceTracks: MediaStreamTrack[] }
      ).voiceTracks.map((track) => track.readyState),
    );
  await page.goto("/judge");
  const record = page.getByRole("button", { name: "Record voice" });
  const judge = page.getByRole("button", { name: "Judge it", exact: true });
  await page
    .getByLabel("Criterion", { exact: true })
    .fill("Explain the equation.");
  await page
    .getByLabel("Content", { exact: true })
    .fill("Start with the given values.");
  await expect(judge).toBeEnabled();
  expect(await trackStates()).toEqual([]);
  await record.click();
  await expect(page.getByRole("timer")).toBeVisible();
  await expect(judge).toBeDisabled();
  await expect(page.getByLabel("Files", { exact: true })).toBeDisabled();
  expect(await trackStates()).toEqual(["live"]);
  await page.getByRole("button", { name: "Cancel recording" }).click();
  await expect(judge).toBeEnabled();
  expect(await trackStates()).toEqual(["ended"]);
  await expect(page.locator("audio")).toHaveCount(0);

  await record.click();
  await expect(page.getByRole("timer")).toHaveText(/0:0[1-9] \/ 2:00/);
  await page.getByRole("button", { name: "Stop and attach" }).click();
  const audio = page.getByLabel(/^Play voice-\d+\.wav$/);
  await expect(audio).toBeVisible();
  await expect
    .poll(() => audio.evaluate((node) => (node as HTMLAudioElement).duration))
    .toBeGreaterThan(0);
  expect(await trackStates()).toEqual(["ended", "ended"]);
  expect(uploads).toEqual([]);
  const response = page.waitForResponse(
    (reply) =>
      reply.url().endsWith("/inspect/") && reply.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Inspect files" }).click();
  const inspected = await response;
  expect(inspected.status()).toBe(200);
  const file = inspected.request().postDataJSON().files[0];
  const wav = Buffer.from(file.content_base64, "base64");
  expect(wav.toString("ascii", 0, 4)).toBe("RIFF");
  expect(wav.toString("ascii", 8, 12)).toBe("WAVE");
  expect(wav.readUInt16LE(20)).toBe(1);
  expect(wav.readUInt16LE(22)).toBe(1);
  expect(wav.readUInt32LE(24)).toBe(16000);
  expect(wav.readUInt16LE(34)).toBe(16);
  expect(wav.readUInt32LE(40)).toBe(wav.length - 44);
  expect(wav.length).toBeLessThanOrEqual(120 * 32000 + 44);
  const reading = (await inspected.json()).read[0];
  expect(reading).toMatchObject({ path: file.path, kind: "audio", error: "" });
  expect(reading.mime_type).toMatch(/^audio\/(x-)?wav$/);
  await page.getByRole("button", { name: "Remove " + file.path }).click();
  await expect(audio).toHaveCount(0);
  await expect(page.getByLabel("Recording evidence")).toHaveCount(0);
  expect(uploads).toEqual(["/api/v1/inspect/"]);
});

test("previews only raster images and removes discarded thumbnails", async ({
  page,
}) => {
  await page.goto("/judge");
  const png = await page.evaluate(
    () => document.createElement("canvas").toDataURL().split(",")[1],
  );
  await page.getByLabel("Files", { exact: true }).setInputFiles([
    {
      name: "misnamed.png",
      mimeType: "image/png",
      buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"/>'),
    },
    {
      name: "answer.png",
      mimeType: "image/png",
      buffer: Buffer.from(png, "base64"),
    },
  ]);
  const thumbnail = page.getByRole("img", { name: "Preview of answer.png" });
  await expect(thumbnail).toBeVisible();
  await expect(
    page.getByRole("img", { name: "Preview of misnamed.png" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Remove answer.png" }).click();
  await expect(thumbnail).toHaveCount(0);
});

import { expect, test } from "@playwright/test";
import sections from "../src/app/docs/sections.json";

test.skip(process.env.NEXT_PUBLIC_SITE_ONLY !== "1", "Requires the site image");

for (const width of [375, 1440]) {
  test(`landing and guides work without a workspace at ${width}px`, async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width, height: 900 });
    const api: string[] = [];
    const errors: string[] = [];
    page.on("request", (req) => {
      if (new URL(req.url()).pathname.startsWith("/api/")) api.push(req.url());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    const paths = [
      "/",
      ...Object.keys(sections).map((key) => (key ? `/docs/${key}` : "/docs")),
    ];
    for (const path of paths) {
      const response = await page.goto(path);
      expect(response?.status(), path).toBe(200);
      await expect(page.locator("h1").first()).toBeVisible();
      const github = page.getByRole("link", { name: /GradeLLM on GitHub/ });
      await expect(github).toBeVisible();
      await expect(github).toHaveAttribute(
        "href",
        "https://github.com/dwin-gharibi/GradeLLM",
      );
      const links = await page.locator("a[href]").evaluateAll((nodes) =>
        nodes
          .map((node) => new URL((node as HTMLAnchorElement).href))
          .filter((url) => url.origin === location.origin)
          .map((url) => url.pathname),
      );
      const invalid = links.filter(
        (url) =>
          !paths.includes(url) && !/^\/(?:guides\/|license\.txt)/.test(url),
      );
      expect.soft([...new Set(invalid)], path).toEqual([]);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect.soft(overflow, path).toBeLessThanOrEqual(1);
    }
    expect(api).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test("the site image omits API, login and grading handlers", async ({
  request,
}) => {
  for (const path of [
    "/api/v1/health/",
    "/login",
    "/signin",
    "/runs",
    "/grade",
  ]) {
    const response = await request.get(path, { maxRedirects: 0 });
    expect(response.status(), path).toBe(404);
  }
});

import { describe, expect, it } from "vitest";

import { safeInternalPath } from "@/lib/navigation";

describe("where the console is willing to send you", () => {
  it("keeps an ordinary path", () => {
    expect(safeInternalPath("/runs")).toBe("/runs");
    expect(safeInternalPath("/runs?status=failed#top")).toBe(
      "/runs?status=failed#top",
    );
  });

  const refused: Record<string, string | null> = {
    "an absolute url": "https://evil.example/harvest",
    "a protocol-relative url": "//evil.example/harvest",
    "a backslash the browser reads as a slash": "/\\evil.example",
    "a script url": "javascript:alert(1)",
    "a url behind whitespace": "  https://evil.example",
    "plain http elsewhere": "http://evil.example",
    "nothing at all": "",
    "a missing value": null,
  };

  for (const [why, value] of Object.entries(refused)) {
    it(`refuses ${why}`, () => {
      expect(safeInternalPath(value)).toBe("/");
    });
  }

  it("cannot be walked out of with dot segments", () => {
    expect(safeInternalPath("/../../etc/passwd")).toBe("/etc/passwd");
  });

  it("takes the fallback it is given", () => {
    expect(safeInternalPath("https://evil.example", "/runs")).toBe("/runs");
  });
});

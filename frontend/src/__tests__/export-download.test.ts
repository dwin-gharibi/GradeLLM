import { renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import {
  readExport,
  supportsExport,
  useFileDownload,
} from "@/app/exports/download";
import { saveFile } from "@/app/exports/datasets";
import { session } from "@/lib/api";

vi.mock("@/app/exports/datasets", () => ({ saveFile: vi.fn() }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

it("offers only formats accepted by each direct export endpoint", () => {
  const scopes = ["run", "cohort", "evidence", "package", "unknown"];
  expect(scopes.filter((scope) => supportsExport("run", scope))).toEqual([
    "run",
    "evidence",
  ]);
  expect(scopes.filter((scope) => supportsExport("assignment", scope))).toEqual(
    ["cohort", "package"],
  );
});

it("checks the declared media type and archive size before saving", async () => {
  const response = (type: string) =>
    new Response("abc", { headers: { "Content-Type": type } });
  await expect(
    readExport(response("text/csv; charset=utf-8"), "text/csv"),
  ).resolves.toHaveProperty("size", 3);
  await expect(
    readExport(response("text/html"), "application/pdf"),
  ).rejects.toThrow(/unexpected file type/);
  await expect(
    readExport(response("application/zip"), "application/zip", 4),
  ).rejects.toThrow(/size changed/);
});

it("drops a late file if its result or workspace is no longer active", async () => {
  const tenant = vi.spyOn(session, "tenant").mockReturnValue("one");
  const { result, rerender } = renderHook((id: string) => useFileDownload(id), {
    initialProps: "first",
  });
  const load = async () => new Blob(["data"]);
  const previous = result.current("first.csv", load);
  rerender("second");
  await expect(previous).resolves.toBe(false);
  const other = result.current("second.csv", load);
  tenant.mockReturnValue("two");
  await expect(other).resolves.toBe(false);
  expect(saveFile).not.toHaveBeenCalled();
  await expect(result.current("current.csv", load)).resolves.toBe(true);
  expect(saveFile).toHaveBeenCalledTimes(1);
});

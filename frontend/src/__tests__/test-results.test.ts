import { expect, test } from "vitest";
import {
  definedCases,
  reportedCases,
  type RunEvidence,
} from "@/lib/test-results";

test("separates pytest, unittest and cargo case names from summary counts", () => {
  const text = [
    "tests/test_form.py::test_submit PASSED [50%]",
    "tests/test_form.py::test_disabled SKIPPED [100%]",
    "test_click (test_page.Page.test_click) ... FAIL",
    "test app::load ... ok",
    "=== 1 failed in 0.42s ===",
  ].join("\n");
  expect(reportedCases(text).map((c) => c.status)).toEqual([
    "Passed",
    "Skipped",
    "Failed",
    "Passed",
  ]);
  expect(reportedCases("4 passed, 3 failed in 0.9s")).toHaveLength(0);
});

test("private test details are withheld even when supplied by an older server", () => {
  const [item] = definedCases([
    {
      key: "tests.defined.case.ui.private",
      value: {
        hidden: true,
        stdout: "answer",
        stderr: "answer",
        skipped: true,
        points: 5,
        awarded: 0,
      },
      summary: "expected answer",
    } as RunEvidence,
  ]);
  expect(item.status).toBe("Skipped");
  expect(item.points).toBe(5);
  expect(JSON.stringify(item)).not.toContain("answer");
});

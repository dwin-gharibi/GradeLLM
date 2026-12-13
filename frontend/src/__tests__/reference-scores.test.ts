import { describe, expect, it } from "vitest";
import {
  evaluateReferences,
  percent,
  readReferences,
  references,
} from "@/lib/reference-scores";

const pairs = [
  ["a", 95, 90],
  ["b", 20, 10],
  ["c", null, 100],
  ["d", 0, 0],
].map(([submission, baseline, candidate]) => ({
  submission: String(submission),
  baseline: {
    run_id: "base" + submission,
    percentage: baseline as number | null,
  },
  candidate: {
    run_id: "new" + submission,
    percentage: candidate as number | null,
  },
}));

describe("instructor score comparison", () => {
  it("uses the same denominator even when one version skips a difficult case", () => {
    const result = evaluateReferences(pairs, { a: "90", b: "15", c: "0" }, 5);
    expect(result).toMatchObject({
      count: 2,
      marked: 3,
      baseline: { meanAbsoluteError: 5, bias: 5, within: 2 },
      candidate: { meanAbsoluteError: 2.5, bias: -2.5, within: 2 },
    });
    expect(result.rows[2]).toMatchObject({
      reference: 0,
      baseline: null,
      candidate: 100,
    });
    expect(result.rows[3]).toMatchObject({ reference: null, candidate: null });
  });
  it("does not treat an empty sample as a perfect result", () => {
    expect(evaluateReferences(pairs, {}, 0)).toMatchObject({
      count: 0,
      baseline: null,
      candidate: null,
    });
  });
  it("includes exact boundaries and rounds floating point noise", () => {
    const result = evaluateReferences(
      [{ ...pairs[0], baseline: { run_id: "e", percentage: 80.4 } }],
      { a: "80.1" },
      0.3,
    );
    expect(result.baseline?.within).toBe(1);
    expect(result.candidate?.within).toBe(0);
  });
  it.each(["-1", "100.1", "NaN", "Infinity", "   ", "", "1e1", "0x10", "8,5"])(
    "rejects ambiguous percentages %j",
    (input) => expect(percent(input)).toBeNull(),
  );
  it("round trips zero through a reference file without serializing run output", () => {
    const data = references("lab", { a: "0", b: "100", c: " " }, 0);
    expect(data.scores).toHaveLength(2);
    expect(readReferences(JSON.stringify(data), "lab", pairs)).toEqual({
      marks: { a: "0", b: "100" },
      tolerance: "0",
    });
  });
  it("rejects other pipelines, non-matched inputs, duplicate rows and invalid scores", () => {
    const file = references("lab", { a: "70" }, 5);
    for (const patch of [
      { pipeline: "other" },
      { scores: [...file.scores, ...file.scores] },
      { scores: [{ submission: "unknown", percentage: 9 }] },
      { scores: [{ submission: "a", percentage: null }] },
      { scores: [{ submission: "a", percentage: 102 }] },
      { tolerance: -1 },
      { format: "old" },
      { scores: [] },
    ]) {
      expect(() =>
        readReferences(JSON.stringify({ ...file, ...patch }), "lab", pairs),
      ).toThrow();
    }
  });
});

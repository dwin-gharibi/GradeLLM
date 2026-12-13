import { describe, expect, it } from "vitest";

import { readOrder, triage } from "@/app/review/triage";
import type { ReviewItem } from "@/lib/api";

const held: ReviewItem[] = [
  {
    learner: "Ada",
    rubric: "web@1",
    run_id: "run-1",
    submission_id: "sub-1",
    points: 8,
    max_points: 10,
    confidence: 0.4,
    reasons: ["Judges disagree"],
    created_at: "2026-01-02T10:00:00Z",
  },
  {
    learner: "Al",
    rubric: "essay@2",
    run_id: "run-2",
    submission_id: "sub-2",
    points: 23,
    max_points: 50,
    confidence: 0.5,
    reasons: ["Missing tests"],
    created_at: "2026-01-01T10:00:00Z",
  },
];

describe("review triage", () => {
  it("combines an exact rubric with a case-insensitive search", () => {
    expect(triage(held, "disaGREe", "web@1", "score")).toEqual([held[0]]);
    expect(triage(held, "Ada", "essay@2", "confidence")).toEqual([]);
  });

  it("compares fractional scores across different rubrics without mutating the queue", () => {
    expect(triage(held, "", "", "score")[0].learner).toBe("Al");
    expect(triage(held, "", "", "oldest")[0].learner).toBe("Al");
    expect(triage(held, "", "", "newest")[0].learner).toBe("Ada");
    expect(held[0].learner).toBe("Ada");
  });

  it("recovers from invalid display preferences", () => {
    expect(readOrder({})).toBe("confidence");
    expect(readOrder("oldest")).toBe("oldest");
  });
});

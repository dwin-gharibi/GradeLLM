import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  changedSettings,
  compareObservations,
  CriterionDeltaTable,
} from "@/components/panels/compare";
import type { CriterionScore, TimelineEntry } from "@/lib/api";
import { diffCriteria } from "@/lib/panels";

function score(points: number, max: number): CriterionScore {
  return {
    criterion_key: "design",
    criterion_title: "Design",
    points,
    max_points: max,
    ratio: points / max,
    confidence: 0.85,
    interval: 0,
    disagreement: 0,
    breakdown: { modalities: [], errors: [], blocked: false },
    evidence_ids: [],
    needs_review: false,
    review_reason: "",
  };
}

describe("run comparison", () => {
  it("distinguishes submission and request metadata from grading settings", () => {
    const rows = [
      "submission.id",
      "submission.assets",
      "rubric.id",
      "created_at",
      "options.grade_request_key",
      "options.replay_of",
      "options.worker_config.judge.panel.created_at",
    ].map((path) => ({ path, left: "a", right: "b", same: false }));
    expect(changedSettings(rows)).toEqual([]);
    expect(
      changedSettings([
        ...rows,
        { path: "rubric.fingerprint", left: "a", right: "b", same: false },
      ]),
    ).toEqual(["Rubric"]);
  });

  it("normalizes scores with different scales and discloses source details", async () => {
    const left = [score(8, 10)],
      right = [score(12, 20)];
    render(
      <CriterionDeltaTable
        rows={diffCriteria(left, right)}
        left={left}
        right={right}
        names={{ a: "Ada", b: "Lin" }}
      />,
    );
    expect(screen.getByText("−20.0")).toBeInTheDocument();
    expect(screen.getByTitle("A 80% · B 60%")).toBeInTheDocument();
    await userEvent.click(screen.getByText("Design"));
    expect(screen.getByText("B · Lin")).toBeVisible();
  });

  it("shows the keys when different criteria share a label", () => {
    const left = [score(5, 10)];
    const right = [{ ...score(5, 10), criterion_key: "design_revised" }];
    render(
      <CriterionDeltaTable
        rows={diffCriteria(left, right)}
        left={left}
        right={right}
      />,
    );
    expect(screen.getByText("design")).toBeVisible();
    expect(screen.getByText("design_revised")).toBeVisible();
    expect(screen.queryByTitle("A 50% · B 50%")).toBeNull();
  });

  it("does not interpret missing criteria as zero scores", () => {
    const right = [score(0, 10)];
    render(
      <CriterionDeltaTable rows={diffCriteria([], right)} right={right} />,
    );
    expect(screen.getByText("B only")).toBeVisible();
    expect(
      screen.queryByText(/every criterion scored identically/i),
    ).toBeNull();
  });

  it("preserves repeated observations and matches each to the right criterion", () => {
    const entry = (criterion: string, summary: string): TimelineEntry => ({
      criterion,
      summary,
      id: summary,
      key: "tests",
      asset: null,
      severity: "info",
      confidence: 1,
      modality: "execution",
      kind: "observation",
      producer: "suite",
      locator: {},
      step: null,
      duration_ms: 1,
      at: "",
      cost_usd: "0",
      is_deterministic: true,
    });
    const a = entry("design", "initial"),
      b = entry("design", "second"),
      c = entry("quality", "other");
    const rows = compareObservations([a, b, c], [c, a]);
    expect(rows.map((item) => item.change)).toEqual([
      "same",
      "only_left",
      "same",
    ]);
  });
});

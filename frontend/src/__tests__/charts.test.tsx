import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  DataTable,
  Histogram,
  JudgeSpread,
  Legend,
  StackedBar,
  TimeSeries,
  modalityColor,
  seriesColor,
} from "@/components/charts";

describe("colour assignment", () => {
  it("gives a modality the same slot wherever it appears", () => {
    expect(modalityColor("execution")).toBe(seriesColor(0));
    expect(modalityColor("static")).toBe(seriesColor(1));
    expect(modalityColor("judge")).toBe(seriesColor(3));
  });

  it("does not repaint the survivors when a series drops out", () => {
    const withStatic = ["execution", "static", "judge"].map(modalityColor);
    const withoutStatic = ["execution", "judge"].map(modalityColor);

    expect(withoutStatic[0]).toBe(withStatic[0]);
    expect(withoutStatic[1]).toBe(withStatic[2]);
  });

  it("wraps rather than inventing a hue past the last slot", () => {
    expect(seriesColor(5)).toBe(seriesColor(0));
  });
});

describe("Histogram", () => {
  const buckets = [
    { label: "0-10", count: 0 },
    { label: "50-60", count: 28 },
    { label: "90-100", count: 3 },
  ];

  it("describes itself to a screen reader", () => {
    render(<Histogram buckets={buckets} />);
    expect(screen.getByRole("img")).toHaveAccessibleName(
      /31 graded submissions/i,
    );
  });

  it("says so when nothing has been graded", () => {
    render(<Histogram buckets={[{ label: "0-10", count: 0 }]} />);
    expect(
      screen.getByText(/no grades have been released/i),
    ).toBeInTheDocument();
  });
});

describe("TimeSeries", () => {
  const point = (label: string, value: number | null) => ({ label, value });

  it("breaks the line at a gap instead of drawing through it", () => {
    const { container } = render(
      <TimeSeries
        points={[
          point("a", 4),
          point("b", 5),
          point("c", null),
          point("d", 6),
          point("e", 8),
        ]}
      />,
    );

    const paths = [...container.querySelectorAll("path")].filter(
      (node) => node.getAttribute("fill") === "none",
    );
    const solid = paths.filter(
      (node) => !node.getAttribute("stroke-dasharray"),
    );
    const dashed = paths.filter((node) =>
      node.getAttribute("stroke-dasharray"),
    );
    expect(solid).toHaveLength(2);
    expect(dashed).toHaveLength(1);
  });

  it("draws a lone observation as a dot, since a point has no line", () => {
    const { container } = render(
      <TimeSeries
        points={[point("a", null), point("b", 5), point("c", null)]}
      />,
    );

    expect(container.querySelectorAll("circle").length).toBeGreaterThan(0);
  });

  it("states a genuinely zero series rather than drawing it on the axis", () => {
    render(
      <TimeSeries
        points={[point("a", 0), point("b", 0)]}
        format={(v) => `$${v}`}
      />,
    );
    expect(screen.getByText("$0")).toBeInTheDocument();
  });

  it("reports an empty window rather than rendering an empty plot", () => {
    render(<TimeSeries points={[point("a", null)]} />);
    expect(screen.getByText(/nothing recorded/i)).toBeInTheDocument();
  });
});

describe("StackedBar", () => {
  const segments = [
    { key: "execution", label: "Execution", value: 0.55 },
    { key: "static", label: "Static", value: 0.2 },
    { key: "judge", label: "Judges", value: 0.15 },
  ];

  it("sizes segments by share of the total, not by raw value", () => {
    const { container } = render(<StackedBar segments={segments} />);
    const execution = container.querySelector<HTMLElement>(
      '[title^="Execution"]',
    );
    expect(execution?.style.width).toMatch(/^61\./);
  });

  it("labels a segment wide enough to hold one", () => {
    render(<StackedBar segments={segments} />);
    expect(screen.getByText("61%")).toBeInTheDocument();
  });

  it("says so when nothing contributed", () => {
    render(<StackedBar segments={[]} />);
    expect(screen.getByText(/nothing contributed/i)).toBeInTheDocument();
  });
});

describe("JudgeSpread", () => {
  it("flags a contested criterion in text, not only in colour", () => {
    render(
      <JudgeSpread
        marks={[
          { judge: "claude", ratio: 0.9 },
          { judge: "or-liquid-free", ratio: 0.5 },
        ]}
        consensus={0.7}
      />,
    );
    expect(screen.getByText(/spread 40 pts/i)).toBeInTheDocument();
  });

  it("says so when no judge scored the criterion", () => {
    render(<JudgeSpread marks={[]} />);
    expect(screen.getByText(/no judge scored/i)).toBeInTheDocument();
  });
});

describe("accessibility fallbacks", () => {
  it("gives every chart a table it can fall back to", () => {
    render(
      <DataTable
        columns={["Band", "Count"]}
        rows={[["50-60", 28]]}
        caption="Score distribution"
      />,
    );
    expect(screen.getByRole("table")).toHaveAccessibleName(
      "Score distribution",
    );
    expect(screen.getByRole("cell", { name: "28" })).toBeInTheDocument();
  });

  it("names every series in the legend", () => {
    render(
      <Legend
        items={[
          { key: "execution", label: "Execution", value: 1 },
          { key: "judge", label: "Judges", value: 1 },
        ]}
      />,
    );
    expect(screen.getByText("Execution")).toBeInTheDocument();
    expect(screen.getByText("Judges")).toBeInTheDocument();
  });
});

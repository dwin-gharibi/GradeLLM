import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import useSWR, { SWRConfig } from "swr";
import { afterEach, expect, it, vi } from "vitest";

import { OverrideForm } from "@/components/panels/run-actions";
import { fetcher, type CriterionScore } from "@/lib/api";

const score: CriterionScore = {
  criterion_key: "units",
  criterion_title: "Measurements",
  points: 1.125,
  max_points: 2,
  ratio: 1.125 / 2,
  confidence: 0.7,
  interval: 0,
  disagreement: 0,
  breakdown: { modalities: [], errors: [], blocked: false },
  evidence_ids: [],
  needs_review: false,
  review_reason: "",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("keeps the exact score and requires explicit, bounded points and a reason", async () => {
  const user = userEvent.setup();
  render(
    <OverrideForm runId="r1" score={score} released onChanged={vi.fn()} />,
  );
  await user.click(screen.getByRole("button", { name: "Override" }));
  expect(screen.getByText(/withdraws the released report/)).toBeVisible();
  const apply = screen.getByRole("button", { name: "Apply correction" });
  const points = screen.getByLabelText("New score");
  expect(points).toHaveValue(1.125);
  await user.type(screen.getByLabelText("Reason"), "Units verified.");
  expect(apply).toBeEnabled();
  for (const value of ["", "-1", "2.5", "1e999"]) {
    fireEvent.change(points, { target: { value } });
    expect(apply).toBeDisabled();
  }
  fireEvent.change(points, { target: { value: "0" } });
  expect(apply).toBeEnabled();
  fireEvent.change(screen.getByLabelText("Reason"), {
    target: { value: "  short  " },
  });
  expect(apply).toBeDisabled();
});

it("discards cancelled drafts and closes an editor when the target changes", async () => {
  const user = userEvent.setup();
  const page = render(
    <OverrideForm runId="r1" score={score} onChanged={vi.fn()} />,
  );
  const open = () =>
    user.click(screen.getByRole("button", { name: "Override" }));
  await open();
  await user.clear(screen.getByLabelText("New score"));
  await user.type(screen.getByLabelText("Reason"), "A draft correction");
  await user.click(screen.getByLabelText(/Feed this correction/));
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await open();
  expect(screen.getByLabelText("New score")).toHaveValue(1.125);
  expect(screen.getByLabelText("Reason")).toHaveValue("");
  expect(screen.getByLabelText(/Feed this correction/)).toBeChecked();
  page.rerender(
    <OverrideForm
      runId="r2"
      score={{ ...score, points: 0.75 }}
      onChanged={vi.fn()}
    />,
  );
  expect(screen.queryByLabelText("New score")).toBeNull();
  await open();
  expect(screen.getByLabelText("New score")).toHaveValue(0.75);
});

function CurrentResult() {
  const run = useSWR<{ points: number }>("/runs/r1/", fetcher);
  const report = useSWR<{ summary: string }>("/runs/r1/report/", fetcher);
  return (
    <p>
      {run.data?.points} points. {report.data?.summary}
    </p>
  );
}

it("refreshes the run and feedback after saving an explicit zero", async () => {
  let saved: { criterion: string; points: number } | undefined;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = String(input);
    if (path.endsWith("/r1/override/")) {
      saved = JSON.parse(String(init?.body));
      return Response.json({ grade: {} });
    }
    if (path.endsWith("/r1/report/"))
      return Response.json({
        summary: saved ? "Corrected report" : "Original report",
      });
    if (path.endsWith("/r1/"))
      return Response.json({ points: saved?.points ?? score.points });
    throw new Error("Unexpected request " + path);
  });
  const user = userEvent.setup();
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <CurrentResult />
      <OverrideForm runId="r1" score={score} onChanged={vi.fn()} />
    </SWRConfig>,
  );
  await screen.findByText("1.125 points. Original report");
  await user.click(screen.getByRole("button", { name: "Override" }));
  await user.clear(screen.getByLabelText("New score"));
  await user.type(screen.getByLabelText("New score"), "0");
  await user.type(screen.getByLabelText("Reason"), "Units were missing.");
  await user.click(screen.getByRole("button", { name: "Apply correction" }));
  await screen.findByText("0 points. Corrected report");
  expect(saved).toMatchObject({ criterion: score.criterion_key, points: 0 });
});

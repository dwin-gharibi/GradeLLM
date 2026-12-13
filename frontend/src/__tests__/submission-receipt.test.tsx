import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";

import { SubmitForm } from "@/components/panels/submit-form";
import type { AssignmentRow } from "@/lib/panels";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const assignment: AssignmentRow = {
  id: "assignment",
  slug: "design",
  title: "Software design",
  description: "",
  instructions: "",
  default_rubric: "rubric",
  due_at: null,
  late_penalty_per_day: 0,
  metadata: {},
};

afterEach(() => vi.restoreAllMocks());

it("opens the saved run when the submission is accepted during a queue outage", async () => {
  const user = userEvent.setup();
  const submit = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    Response.json(
      {
        submission: { id: "submission", attempt: 1, asset_count: 1 },
        evaluation: {
          started: false,
          awaiting_dispatch: true,
          run_id: "saved-run",
        },
      },
      { status: 201 },
    ),
  );
  const receipt = vi.fn();
  render(
    <SubmitForm
      assignments={[assignment]}
      rubrics={[]}
      canGrade
      canChooseLearner={false}
      onSubmitted={receipt}
    />,
  );
  await user.type(screen.getByLabelText("Path of file 1"), "design.md");
  await user.type(
    screen.getByLabelText("Contents of file 1"),
    "Save the grading request.",
  );
  await user.click(screen.getByRole("button", { name: "Submit and grade" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/saved-run"));
  expect(submit).toHaveBeenCalledTimes(1);
  expect(receipt).toHaveBeenCalledWith(expect.stringContaining("Attempt 1"));
});

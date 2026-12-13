import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, expect, it, vi } from "vitest";

import { SetupStep } from "@/app/grade/setup";
import { blankSolution, solutionError } from "@/app/grade/solution";
import { QuestionStep, type Brief } from "@/app/grade/brief";
import type { Collected } from "@/app/grade/collected";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

afterEach(() => {
  vi.restoreAllMocks();
  push.mockReset();
});

it("requires distinct relative paths for pasted and attached work", () => {
  const file = new File(["answer"], "solution.txt");
  const solution = { ...blankSolution, text: "text", uploads: [file] };
  expect(solutionError(solution)).toMatch(/unique name/);
  expect(solutionError({ ...solution, path: "../answer.py" })).toMatch(
    /relative path/,
  );
  expect(solutionError({ ...solution, path: "src/answer.py" })).toBe("");
});

it("resolves the linked assignment’s exact rubric outside the first library page", async () => {
  const linked = {
    id: "a",
    slug: "essay",
    title: "Essay",
    default_rubric: "required",
  } as Brief["assignment"];
  const rubric = {
    id: "required",
    title: "Writing",
    total_points: 10,
    version: 2,
    criteria: [{ id: "c", title: "Clarity", weight: 10 }],
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/assignments/?"))
      return Response.json({ count: 1, results: [linked] });
    if (url.includes("/rubrics/?"))
      return Response.json({
        count: 201,
        results: [{ ...rubric, id: "other", title: "Other", is_default: true }],
      });
    if (url.endsWith("/rubrics/required/")) return Response.json(rubric);
    throw new Error("Unexpected URL " + url);
  });
  const ready = vi.fn();
  const user = userEvent.setup();
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <QuestionStep
        initial={null}
        linked={linked}
        canAuthor={false}
        onReady={ready}
      />
    </SWRConfig>,
  );
  await screen.findByRole("option", { name: /Writing .* assignment default/ });
  await user.click(
    screen.getByRole("button", { name: "Continue to solution" }),
  );
  expect(ready).toHaveBeenCalledWith({ assignment: linked, rubric });
});

it("requires a scoring test without fetching judges when the panel is off", async () => {
  const api = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) => {
      if (String(input).includes("/grading-options/")) {
        return Response.json({
          panel: [],
          max_panel_size: 1,
          panel_enabled: false,
          tests_enabled: true,
          suites: [
            {
              id: "a",
              title: "Build",
              active_cases: 1,
              can_score: true,
              criterion_key: "code",
            },
            {
              id: "b",
              title: "Log",
              active_cases: 1,
              can_score: false,
              criterion_key: "",
            },
          ],
        });
      }
      throw new Error("Unplanned request");
    });
  const user = userEvent.setup();
  const brief = {
    assignment: { id: "a", slug: "code" },
    rubric: {
      id: "r",
      total_points: 10,
      criteria: [{ title: "Output", key: "code" }],
    },
  } as unknown as Brief;
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <SetupStep
        brief={brief}
        solution={{ ...blankSolution, text: "Answer" }}
        canAuthor
        back={vi.fn()}
      />
    </SWRConfig>,
  );
  const start = await screen.findByRole("button", { name: "Start grading" });
  await waitFor(() => expect(start).toBeEnabled());
  await user.click(screen.getByRole("checkbox", { name: /Build/ }));
  expect(start).toBeDisabled();
  expect(screen.getByText(/Select an active suite/)).toBeVisible();
  expect(screen.getByRole("checkbox", { name: /Log/ })).toBeChecked();
  expect(api.mock.calls.some(([url]) => String(url).endsWith("/judges/"))).toBe(
    false,
  );
});

it("stops before uploading if the reviewed assignment slug has changed", async () => {
  const brief = {
    assignment: { id: "a", slug: "essay" },
    rubric: { id: "r", total_points: 10, criteria: [] },
  } as unknown as Brief;
  const writes = vi.fn();
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") writes(url);
    if (url.endsWith("/assignments/a/"))
      return Response.json({ ...brief.assignment, slug: "renamed" });
    if (url.endsWith("/rubrics/r/")) return Response.json(brief.rubric);
    if (url.includes("/grading-options/"))
      return Response.json({
        panel_enabled: false,
        tests_enabled: true,
        suites: [
          { id: "t", title: "Output", active_cases: 1, can_score: true },
        ],
      });
    throw new Error("Unexpected URL " + url);
  });
  const user = userEvent.setup();
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <SetupStep
        brief={brief}
        solution={{ ...blankSolution, text: "Answer" }}
        canAuthor
        back={vi.fn()}
      />
    </SWRConfig>,
  );
  await user.click(
    await screen.findByRole("button", { name: "Start grading" }),
  );
  expect(await screen.findByText(/question or rubric changed/)).toBeVisible();
  expect(writes).not.toHaveBeenCalled();
});

async function rejectedLaunch(existing?: Collected) {
  const requests: Array<{ url: string; body: Record<string, unknown> }> = [];
  const assignment = { id: "a", slug: "essay", instructions: "Write an essay" };
  const rubric = { id: "r", total_points: 10, criteria: [], fingerprint: "v1" };
  const judge = { name: "heuristic", available: true, model: "v1" };
  const suite = { id: "t", title: "Output", active_cases: 1, can_score: true };
  let attempts = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") {
      requests.push({ url, body: JSON.parse(String(init.body)) });
    }
    if (url.endsWith("/assignments/a/")) return Response.json(assignment);
    if (url.endsWith("/rubrics/r/")) return Response.json(rubric);
    if (url.endsWith("/judges/")) return Response.json({ judges: [judge] });
    if (url.includes("/grading-options/")) {
      return Response.json({
        panel: ["heuristic"],
        brief_revision: "reviewed-version",
        max_panel_size: 1,
        panel_enabled: true,
        tests_enabled: true,
        suites: [suite],
      });
    }
    if (existing && url.endsWith("/submissions/" + existing.id + "/"))
      return Response.json(existing);
    if (url.endsWith("/submissions/"))
      return Response.json({ submission: { id: "saved", attempt: 3 } });
    if (url.endsWith("/runs/")) {
      attempts += 1;
      return attempts === 1
        ? Response.json({ detail: "No available slots" }, { status: 429 })
        : Response.json({ run: { id: "result" } }, { status: 202 });
    }
    throw new Error("Unexpected URL " + url);
  });

  const user = userEvent.setup();
  const brief = {
    assignment: { ...assignment },
    rubric: { ...rubric },
  } as unknown as Brief;
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <SetupStep
        brief={brief}
        existing={existing}
        solution={{ ...blankSolution, text: "Answer" }}
        canAuthor
        back={vi.fn()}
      />
    </SWRConfig>,
  );
  await user.click(
    await screen.findByRole("button", { name: "Start grading" }),
  );
  expect(await screen.findByText("No available slots")).toBeVisible();
  return { user, requests, assignment, rubric, judge, suite };
}

it("retains one saved solution through a rejected launch and retries the same request", async () => {
  const { user, requests } = await rejectedLaunch();
  await user.click(
    await screen.findByRole("button", { name: "Retry grading" }),
  );
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/result"));
  expect(
    requests.filter((item) => item.url.endsWith("/submissions/")),
  ).toHaveLength(1);
  expect(requests.map((item) => item.body.grading_request_id)).toEqual([
    expect.any(String),
    requests[0].body.grading_request_id,
    requests[0].body.grading_request_id,
  ]);
  expect(requests[2].body.submission).toBe("saved");
  expect(requests[2].body.reviewed_brief).toBe("reviewed-version");
  expect(requests.slice(1).map(({ body }) => body.reviewed_attempt)).toEqual([
    3, 3,
  ]);
});

it("sends the reviewed attempt when grading saved work without uploading again", async () => {
  const saved = {
    id: "from-connector",
    assignment: "a",
    learner: { id: "learner" },
    attempt: 7,
    assets: [{ id: "file", path: "answer.txt", content_hash: "abc" }],
  } as Collected;
  const { requests } = await rejectedLaunch(saved);
  expect(requests).toHaveLength(1);
  expect(requests[0].body).toMatchObject({
    submission: saved.id,
    reviewed_attempt: 7,
  });
});

it.each(["question", "rubric"] as const)(
  "blocks a retry after a %s change and links to the saved solution",
  async (changed) => {
    const { user, requests, assignment, rubric } = await rejectedLaunch();
    if (changed === "question") assignment.instructions = "New instructions";
    else rubric.fingerprint = "v2";
    await user.click(screen.getByRole("button", { name: "Retry grading" }));
    expect(await screen.findByText(/question or rubric changed/)).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Review updated question and rubric" }),
    ).toHaveAttribute("href", "/grade?submission=saved");
    expect(requests).toHaveLength(2);
    expect(push).not.toHaveBeenCalled();
  },
);

it.each(["judge", "suite"] as const)(
  "requires review of a changed %s before retrying with the same upload",
  async (changed) => {
    const { user, requests, judge, suite } = await rejectedLaunch();
    if (changed === "judge") judge.model = "v2";
    else suite.id = "replacement";
    await user.click(screen.getByRole("button", { name: "Retry grading" }));
    expect(await screen.findByText(/judges or tests changed/)).toBeVisible();
    expect(requests).toHaveLength(2);
    expect(push).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Retry grading" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/result"));
    expect(requests).toHaveLength(3);
    expect(requests[2].body).toMatchObject({
      grading_request_id: requests[0].body.grading_request_id,
      submission: "saved",
      options: { test_suite_ids: [suite.id] },
    });
  },
);

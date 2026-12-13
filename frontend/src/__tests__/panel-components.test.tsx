import { Suspense } from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  usePathname: () => "/runs/run-1",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

import RunDetail from "@/app/runs/[id]/page";

import { StepTrace, WorkerTable } from "@/components/panels/run-steps";
import { ManifestSummary, PlanSummary } from "@/components/panels/run-plan";
import { ClusterCard, MatchTable } from "@/components/panels/integrity";
import {
  AssetDetail,
  AssetList,
  RunHistory,
} from "@/components/panels/submission";
import {
  CriterionDeltaTable,
  EvidenceDeltaList,
  ManifestDeltaTable,
} from "@/components/panels/compare";
import { SearchList } from "@/components/panels/search-list";
import { AssignmentEditor } from "@/components/panels/assignment-editor";
import { RubricEditor } from "@/components/panels/rubric-editor";
import { DryRunConsole } from "@/components/panels/rule-editor";
import { OverrideForm } from "@/components/panels/run-actions";
import type { CriterionScore, Run, TimelineEntry } from "@/lib/api";
import {
  diffCriteria,
  diffEvidence,
  diffManifest,
  type AssetRow,
  type IntegrityCluster,
  type RubricRow,
  type RuleSetRow,
  type StepRow,
} from "@/lib/panels";

function stubFetch(status: number, body: unknown) {
  const spy = vi.fn(async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }));
  vi.stubGlobal("fetch", spy);
  return spy;
}

beforeEach(() => {
  window.localStorage.clear();
  window.localStorage.setItem("gradellm.token", "glm_test");
  window.localStorage.setItem("gradellm.tenant", "demo");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function step(overrides: Partial<StepRow>): StepRow {
  return {
    id: Math.random().toString(36),
    worker: "code.metrics",
    worker_version: "0.2.0",
    label: "code.metrics:lru.py",
    status: "succeeded",
    cache_hit: false,
    attempts: 1,
    duration_ms: 120,
    cost_usd: "0.000000",
    tokens_used: 0,
    error: "",
    output: { complexity: 7, lines_code: 24 },
    started_at: "2026-08-28T12:37:44.000Z",
    finished_at: "2026-08-28T12:37:44.120Z",
    ...overrides,
  };
}

describe("StepTrace", () => {
  it("says outright when a run did no work", () => {
    render(
      <StepTrace
        steps={[
          step({ status: "cached", cache_hit: true, duration_ms: 0 }),
          step({ status: "cached", cache_hit: true, duration_ms: 0 }),
        ]}
      />,
    );
    expect(
      screen.getByText(/no worker executed on this run/i),
    ).toBeInTheDocument();
  });

  it("shows the error text of a failed step rather than only its colour", () => {
    render(
      <StepTrace
        steps={[
          step({ status: "failed", error: "the sandbox refused to start" }),
        ]}
      />,
    );
    expect(
      screen.getByText(/the sandbox refused to start/i),
    ).toBeInTheDocument();
  });

  it("marks a step that had to be retried", () => {
    render(<StepTrace steps={[step({ attempts: 3 })]} />);
    expect(screen.getByText("3 tries")).toBeInTheDocument();
  });
});

describe("WorkerTable", () => {
  it("declines to report a mean for a worker that only ever hit cache", () => {
    render(
      <WorkerTable
        steps={[
          step({
            worker: "judge.panel",
            status: "cached",
            cache_hit: true,
            duration_ms: 0,
          }),
        ]}
      />,
    );
    const row = screen.getByRole("row", { name: /judge\.panel/ });
    expect(within(row).getByText("100%")).toBeInTheDocument();
    expect(within(row).getByText("—")).toBeInTheDocument();
  });
});

describe("PlanSummary", () => {
  it("raises an alert for a worker the rubric needs and this deployment lacks", () => {
    render(
      <PlanSummary
        plan={{
          step_count: 19,
          by_worker: { "code.metrics": 2, "judge.panel": 3 },
          estimated_duration_s: 692,
          missing_workers: ["media.ocr"],
          unavailable_workers: [],
          notes: [],
        }}
      />,
    );
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("media.ocr");
    expect(alert).toHaveTextContent(/scored on less evidence/i);
  });

  it("names every worker in the legend, so the bar is not read by colour alone", () => {
    render(
      <PlanSummary
        plan={{
          step_count: 5,
          by_worker: { "code.metrics": 2, "judge.panel": 3 },
          estimated_duration_s: 30,
          missing_workers: [],
          unavailable_workers: [],
          notes: [],
        }}
      />,
    );
    expect(screen.getByText("judge.panel ×3")).toBeInTheDocument();
    expect(screen.getByText("code.metrics ×2")).toBeInTheDocument();
  });
});

describe("ManifestSummary", () => {
  it("shows the fingerprint a replay would have to match", () => {
    render(
      <ManifestSummary
        manifest={{
          seed: 0,
          rubric: {
            id: "r",
            slug: "data-structures",
            version: 1,
            fingerprint: "fd180bb3cf652f6de1489081102ebc2d",
          },
          judges: { heuristic: "0.1.0" },
          workers: { "code.metrics": "0.2.0" },
        }}
      />,
    );
    expect(screen.getByText("fd180bb3cf652f6d")).toBeInTheDocument();
    expect(screen.getByText("Judges pinned")).toBeInTheDocument();
  });
});

const cluster: IntegrityCluster = {
  id: "sub-a",
  members: [
    { submissionId: "sub-a", learner: "Ada Lovelace", runId: "run-1" },
    { submissionId: "sub-b", learner: "Luca Weber", runId: null },
  ],
  files: [{ path: "lru.py", occurrences: 4, exact: true }],
  exact: true,
  maxSimilarity: 1,
  findings: 2,
};

describe("integrity panels", () => {
  it("says which group is byte-identical rather than merely similar", () => {
    render(<ClusterCard cluster={cluster} rank={1} />);
    expect(
      screen.getByText(/byte-identical across the group/i),
    ).toBeInTheDocument();
    expect(screen.getByText("identical")).toBeInTheDocument();
  });

  it("explains a member the window could not reach on its own", () => {
    render(<ClusterCard cluster={cluster} rank={1} />);
    expect(screen.getByText("named by a match")).toBeInTheDocument();
  });

  it("expands a match to the file and the similarity behind it", () => {
    render(
      <MatchTable
        matches={[
          {
            path: "lru.py",
            matched_path: "cache.py",
            matched_submission: "sub-b",
            similarity: 0.94,
          },
        ]}
      />,
    );
    expect(screen.getByRole("cell", { name: "lru.py" })).toBeInTheDocument();
    expect(screen.getByText("94%")).toBeInTheDocument();
    expect(screen.getByText(/as cache\.py/)).toBeInTheDocument();
  });
});

const asset: AssetRow = {
  id: "asset-1",
  path: "lru.py",
  kind: "source_code",
  mime_type: "text/x-python",
  language: "python",
  size_bytes: 409,
  content_hash:
    "172efc938625a23f0c5d8d11e7be40cbcc7872a01a1e790c3a565bc6408e1824",
  detected: {
    scripts: ["latin"],
    text_language: "en",
    detection_confidence: 0.8,
    is_rtl: false,
  },
  metadata: {},
};

describe("submission panels", () => {
  it("shows the whole content hash, so a duplicate claim can be checked elsewhere", () => {
    render(<AssetDetail asset={asset} observations={[]} steps={[]} />);
    expect(screen.getByText(asset.content_hash)).toBeInTheDocument();
  });

  it("attaches each worker's measurements to the file they were made about", () => {
    render(
      <AssetDetail
        asset={asset}
        observations={[]}
        steps={[
          step({ label: "code.metrics:lru.py" }),
          step({ label: "code.metrics:other.py" }),
        ]}
      />,
    );
    expect(screen.getByText("complexity")).toBeInTheDocument();
    expect(screen.getAllByText("code.metrics")).toHaveLength(1);
  });

  it("marks the selected file for assistive technology, not only visually", async () => {
    const onSelect = vi.fn();
    render(
      <AssetList assets={[asset]} selected="asset-1" onSelect={onSelect} />,
    );
    expect(screen.getByRole("button", { name: /lru\.py/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
    await userEvent.click(screen.getByRole("button", { name: /lru\.py/ }));
    expect(onSelect).toHaveBeenCalledWith("asset-1");
  });

  it("raises an alert when two runs of one submission disagreed", () => {
    const run = (id: string, percentage: number): Run => ({
      id,
      submission: "sub-a",
      rubric: "rub-1",
      status: "completed",
      started_at: null,
      finished_at: null,
      duration_ms: 200,
      total_cost_usd: "0.000000",
      total_tokens: 0,
      error: "",
      grade: {
        total_points: percentage,
        max_points: 100,
        percentage,
        letter: "B",
        passed: true,
        confidence: 0.85,
        interval_low: percentage - 4,
        interval_high: percentage + 4,
        needs_human_review: false,
        review_reasons: [],
        adjustments: [],
        released_at: null,
      },
      criterion_scores: [],
      progress: { total: 19, done: 19, ratio: 1 },
      created_at: "2026-08-28T12:37:00.000Z",
    });

    render(
      <RunHistory runs={[run("aaaaaaaa-1", 78.8), run("bbbbbbbb-2", 80.6)]} />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/did not agree/i);
  });
});

function score(overrides: Partial<CriterionScore>): CriterionScore {
  return {
    criterion_key: "documentation",
    criterion_title: "Documentation",
    ratio: 0.72,
    points: 18.1,
    max_points: 25,
    confidence: 0.83,
    interval: 3,
    disagreement: 0,
    breakdown: {
      modalities: [
        {
          modality: "rule",
          ratio: 0.875,
          weight: 0.3,
          evidence_count: 8,
          detail: {},
        },
      ],
      errors: [],
      blocked: false,
    },
    evidence_ids: [],
    needs_review: false,
    review_reason: "",
    ...overrides,
  };
}

describe("comparison panels", () => {
  it("states in words that a replay reproduced the mark exactly", () => {
    render(
      <CriterionDeltaTable rows={diffCriteria([score({})], [score({})])} />,
    );
    expect(
      screen.getByText(/every criterion scored identically/i),
    ).toBeInTheDocument();
  });

  it("labels the direction of a move rather than leaving it to colour", () => {
    render(
      <CriterionDeltaTable
        rows={diffCriteria([score({})], [score({ points: 20 })])}
      />,
    );
    expect(screen.getByText("+1.9")).toBeInTheDocument();
    expect(screen.getByText(/1 of 1 criteria moved/i)).toBeInTheDocument();
  });

  it("hides unchanged observations until they are asked for, then keeps the claim checkable", () => {
    const rows = diffEvidence(
      [
        {
          key: "tests.passed",
          asset: null,
          summary: "8 passed",
          confidence: 1,
          severity: "info",
          modality: "execution",
        },
        {
          key: "structure.ci",
          asset: null,
          summary: "No CI",
          confidence: 1,
          severity: "low",
          modality: "rule",
        },
      ],
      [
        {
          key: "tests.passed",
          asset: null,
          summary: "10 passed",
          confidence: 1,
          severity: "info",
          modality: "execution",
        },
        {
          key: "structure.ci",
          asset: null,
          summary: "No CI",
          confidence: 1,
          severity: "low",
          modality: "rule",
        },
      ],
    );

    const { rerender } = render(
      <EvidenceDeltaList rows={rows} showUnchanged={false} />,
    );
    expect(screen.queryByText("unchanged")).not.toBeInTheDocument();
    expect(screen.getByText("changed")).toBeInTheDocument();

    rerender(<EvidenceDeltaList rows={rows} showUnchanged />);
    expect(screen.getByText("unchanged")).toBeInTheDocument();
  });

  it("says the configuration was identical instead of drawing an empty table", () => {
    const manifest = {
      seed: 0,
      rubric: { id: "r", slug: "ds", version: 1, fingerprint: "aaa" },
    };
    render(<ManifestDeltaTable rows={diffManifest(manifest, manifest)} />);
    expect(screen.getByText(/identical configuration/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows both sides of a rubric change when there is one", () => {
    render(
      <ManifestDeltaTable
        rows={diffManifest(
          { rubric: { id: "r", slug: "ds", version: 1, fingerprint: "aaa" } },
          { rubric: { id: "r", slug: "ds", version: 2, fingerprint: "bbb" } },
        )}
      />,
    );
    expect(
      screen.getByRole("cell", { name: "rubric.fingerprint" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "bbb" })).toBeInTheDocument();
  });
});

describe("SearchList", () => {
  it("is a listbox whose active option is the one the arrows landed on", () => {
    render(
      <SearchList
        listId="results"
        active={1}
        onActiveChange={() => {}}
        onChoose={() => {}}
        hits={[
          {
            id: "1",
            group: "run",
            title: "7a8ca199",
            detail: "completed",
            href: "/runs/1",
            score: 90,
          },
          {
            id: "2",
            group: "learner",
            title: "Ada Lovelace",
            detail: "ada@demo.edu",
            href: "/learners/2",
            score: 80,
          },
        ]}
      />,
    );

    const options = screen.getAllByRole("option");
    expect(options).toHaveLength(2);
    expect(options[1]).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("listbox")).toHaveAccessibleName("Search results");
  });
});

describe("AssignmentEditor", () => {
  it("sends a PATCH of only what the form holds, to the assignment being edited", async () => {
    const fetchSpy = stubFetch(200, { id: "a1" });
    const onChanged = vi.fn();

    render(
      <AssignmentEditor
        assignment={{
          id: "a1",
          slug: "lru-cache",
          title: "Implement an LRU cache",
          description: "Build a bounded cache.",
          instructions: "",
          default_rubric: null,
          due_at: null,
          late_penalty_per_day: 0.05,
          metadata: {},
        }}
        rubrics={[]}
        onChanged={onChanged}
      />,
    );

    await userEvent.click(
      screen.getByRole("button", { name: /save changes/i }),
    );

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/assignments/a1/");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toMatchObject({
      slug: "lru-cache",
      title: "Implement an LRU cache",
      late_penalty_per_day: 0.05,
    });
  });

  it("shows the server's rejection word for word, against the field it names", async () => {
    stubFetch(400, { slug: ["This field is required."] });

    render(
      <AssignmentEditor assignment={null} rubrics={[]} onChanged={vi.fn()} />,
    );

    await userEvent.type(screen.getByLabelText("Slug"), "x");
    await userEvent.type(screen.getByLabelText("Title"), "x");
    await userEvent.click(
      screen.getByRole("button", { name: /create assignment/i }),
    );

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "This field is required.",
      ),
    );
    const slug = screen.getByLabelText("Slug");
    expect(slug).toHaveAttribute("aria-invalid", "true");
    expect(slug).toHaveAccessibleDescription("This field is required.");
  });

  it("will not let a slug be renamed, because integrations address it", () => {
    render(
      <AssignmentEditor
        assignment={{
          id: "a1",
          slug: "lru-cache",
          title: "T",
          description: "",
          instructions: "",
          default_rubric: null,
          due_at: null,
          late_penalty_per_day: 0,
          metadata: {},
        }}
        rubrics={[]}
        onChanged={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("Slug")).toBeDisabled();
  });
});

const rubric: RubricRow = {
  id: "r1",
  slug: "data-structures",
  version: 1,
  title: "Data structures",
  description: "",
  total_points: 100,
  pass_threshold: 0.5,
  judge_mode: "balanced",
  voting_strategy: "weighted",
  review_confidence_threshold: 0.6,
  review_disagreement_threshold: 0.2,
  grade_bands: [],
  fingerprint: "fd180bb3cf652f6de1489081102ebc2d",
  is_locked: true,
  is_default: true,
  criteria: [
    {
      id: "c1",
      key: "correctness",
      title: "Correctness",
      description: "It works, including the edges.",
      weight: 100,
      order: 0,
      applies_to_kinds: ["source_code"],
      modality_weights: {
        execution: 0.55,
        static: 0.2,
        judge: 0.15,
        rule: 0.1,
      },
      judge_prompt: "",
      score_anchors: [],
      is_critical: false,
      is_optional: false,
      checks: [],
    },
  ],
  total_weight: 100,
  created_at: "2026-08-28T12:15:39.741790Z",
};

describe("RubricEditor", () => {
  it("only allows a new version for protected rubrics", () => {
    render(<RubricEditor rubric={rubric} onChanged={vi.fn()} />);
    expect(screen.getByText(/version is protected/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save as v2" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  });

  it("keeps pending edits visible if grading starts before a draft is saved", async () => {
    stubFetch(400, [
      "This rubric has been used to grade and cannot be edited. POST to /versions to create a new version.",
    ]);

    render(
      <RubricEditor
        rubric={{ ...rubric, is_locked: false }}
        onChanged={vi.fn()}
      />,
    );
    await userEvent.type(screen.getByLabelText("Rubric name"), " exam");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        /POST to \/versions to create a new version/,
      ),
    );
    expect(screen.getByLabelText("Rubric name")).toHaveValue(
      "Data structures exam",
    );
  });

  it("cuts the next version through the endpoint that accepts one", async () => {
    const fetchSpy = stubFetch(201, {
      ...rubric,
      id: "r2",
      version: 2,
      is_locked: false,
    });
    const onChanged = vi.fn();

    render(<RubricEditor rubric={rubric} onChanged={onChanged} />);
    await userEvent.click(
      screen.getByRole("button", { name: /^Correctness/i }),
    );
    await userEvent.type(screen.getByLabelText("Criterion name"), " and tests");
    await userEvent.click(screen.getByRole("button", { name: "Save as v2" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/rubrics/r1/versions/");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toMatchObject({
      pass_threshold: 0.5,
      criteria: [{ title: "Correctness and tests", weight: 100 }],
    });
  });

  it("shows every modality weight rather than only the criterion's points", () => {
    render(
      <RubricEditor rubric={rubric} onChanged={vi.fn()} editable={false} />,
    );
    expect(screen.getByText("Execution 55%")).toBeInTheDocument();
    expect(screen.getByText("Rules 10%")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("rebalances points after a criterion is duplicated", async () => {
    render(<RubricEditor rubric={rubric} onChanged={vi.fn()} />);
    await userEvent.click(
      screen.getByRole("button", { name: /^Correctness/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Duplicate Correctness" }),
    );
    expect(screen.getByRole("button", { name: "Save as v2" })).toBeDisabled();
    await userEvent.click(
      screen.getByRole("button", { name: "Split points evenly" }),
    );
    expect(screen.getByLabelText("Points")).toHaveValue(50);
    expect(screen.getByRole("button", { name: "Save as v2" })).toBeEnabled();
  });
});

describe("DryRunConsole", () => {
  const ruleSet: RuleSetRow = {
    id: "rs1",
    slug: "baseline",
    version: 1,
    title: "Baseline requirements",
    description: "",
    source: `- id: readme_present
  assert:
    - {fact: submission.filenames, contains: README.md}
  message: "The submission has no README."
`,
    applies_to_kinds: [],
    is_active: true,
    rule_count: 1,
    created_at: "2026-08-28T12:15:39.741790Z",
  };

  it("seeds the facts editor from the facts the rules actually read", () => {
    render(<DryRunConsole ruleSet={ruleSet} />);
    expect(screen.getByLabelText("Facts")).toHaveValue(
      JSON.stringify(
        { "submission.filenames": ["README.md", "main.py"] },
        null,
        2,
      ),
    );
    expect(screen.getByText(/seeded from the 1 facts/i)).toBeInTheDocument();
  });

  it("reports a rule that never fired as not applicable, not as a pass", () => {
    const fetchSpy = stubFetch(200, {
      results: [
        {
          id: "readme_present",
          applicable: false,
          passed: true,
          message: "No README.",
          detail: {},
        },
      ],
    });

    render(<DryRunConsole ruleSet={ruleSet} />);
    return userEvent
      .click(screen.getByRole("button", { name: /run the rules/i }))
      .then(async () => {
        await waitFor(() =>
          expect(screen.getByText("not applicable")).toBeInTheDocument(),
        );
        const [url, init] = fetchSpy.mock.calls[0] as unknown as [
          string,
          RequestInit,
        ];
        expect(url).toBe("/api/v1/rule-sets/rs1/dry_run/");
        expect(JSON.parse(String(init.body))).toEqual({
          facts: { "submission.filenames": ["README.md", "main.py"] },
        });
      });
  });

  it("refuses to send facts that are not JSON, and says so", async () => {
    const fetchSpy = stubFetch(200, { results: [] });
    render(<DryRunConsole ruleSet={ruleSet} />);

    await userEvent.clear(screen.getByLabelText("Facts"));
    await userEvent.type(screen.getByLabelText("Facts"), "not json");
    await userEvent.click(
      screen.getByRole("button", { name: /run the rules/i }),
    );

    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("OverrideForm", () => {
  const criterion = score({});

  it("will not record a correction without a reason", async () => {
    render(
      <OverrideForm runId="run-1" score={criterion} onChanged={vi.fn()} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Override" }));
    expect(
      screen.getByRole("button", { name: /apply correction/i }),
    ).toBeDisabled();
  });

  it("sends the correction with the calibration choice the reviewer made", async () => {
    const fetchSpy = stubFetch(200, { grade: {} });
    render(
      <OverrideForm runId="run-1" score={criterion} onChanged={vi.fn()} />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Override" }));
    await userEvent.type(
      screen.getByLabelText("Reason"),
      "The sandbox timed out; the tests do pass.",
    );
    await userEvent.click(
      screen.getByLabelText(
        /feed this correction back into judge calibration/i,
      ),
    );
    await userEvent.click(
      screen.getByRole("button", { name: /apply correction/i }),
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/runs/run-1/override/");
    expect(JSON.parse(String(init.body))).toEqual({
      criterion: "documentation",
      points: 18.1,
      reason: "The sandbox timed out; the tests do pass.",
      use_for_calibration: false,
    });
  });
});

describe("panels dropped into the run detail screen", () => {
  it("renders a whole run's step trace, plan and integrity from real payload shapes", () => {
    const timeline: TimelineEntry[] = [
      {
        id: "e1",
        at: "2026-08-28T12:37:44.019363+00:00",
        producer: "code.metrics@0.2.0",
        step: "code.metrics:lru.py",
        kind: "metric",
        modality: "static",
        severity: "info",
        key: "code.lines_total",
        summary: "31 lines in lru.py",
        asset: "lru.py",
        criterion: null,
        confidence: 1,
        locator: {},
        duration_ms: 0,
        cost_usd: "0.000000",
        is_deterministic: true,
      },
    ];

    render(
      <>
        <StepTrace
          steps={[step({ status: "cached", cache_hit: true, duration_ms: 0 })]}
        />
        <PlanSummary
          plan={{
            step_count: 19,
            by_worker: { "judge.panel": 3 },
            estimated_duration_s: 692,
            missing_workers: [],
            unavailable_workers: [],
            notes: [],
          }}
        />
        <AssetDetail asset={asset} observations={timeline} steps={[]} />
      </>,
    );

    expect(screen.getByText(/no worker executed/i)).toBeInTheDocument();
    expect(screen.getByText("12 min")).toBeInTheDocument();
    expect(screen.getByText("31 lines in lru.py")).toBeInTheDocument();
    expect(
      screen.getByText(/1 observation about this file/i),
    ).toBeInTheDocument();
  });

  it("surfaces an error note when CriterionCard.save() fails", async () => {
    const runPayload: Run = {
      id: "run-1",
      assignment_id: "assign-1",
      assignment_title: "LRU Cache",
      submission_id: "sub-1",
      learner: "Sara Karimi",
      status: "completed",
      progress: { done: 3, total: 3 },
      duration_ms: 1200,
      cost_usd: "0.01",
      error: null,
      created_at: "2026-12-08T10:00:00Z",
      started_at: "2026-12-08T10:00:00Z",
      finished_at: "2026-12-08T10:00:01Z",
      grade: {
        total_points: 16,
        max_points: 20,
        percentage: 80,
        passed: true,
        letter: "B",
        confidence: 0.9,
        interval_low: 15,
        interval_high: 17,
        released_at: null,
        needs_human_review: false,
        review_reasons: [],
        adjustments: [],
      },
      criterion_scores: [
        {
          criterion_key: "correctness",
          criterion_title: "Correctness",
          points: 16,
          max_points: 20,
          confidence: 0.9,
          disagreement: 0,
          needs_review: false,
          review_reason: "",
          breakdown: {
            modalities: [],
            errors: [],
          },
          parts: [],
        },
      ],
      manifest: null,
      plan: null,
    } as unknown as Run;

    const fetchSpy = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/me/")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ permissions: ["run.read", "run.override"] }),
          };
        }
        if (init?.method === "POST" && url.endsWith("/override/")) {
          return {
            ok: false,
            status: 400,
            json: async () => ({ detail: "Override rejected" }),
          };
        }
        return {
          ok: true,
          status: 200,
          json: async () => runPayload,
        };
      },
    );
    vi.stubGlobal("fetch", fetchSpy);

    await act(async () => {
      render(
        <SWRConfig value={{ provider: () => new Map() }}>
          <Suspense fallback={null}>
            <RunDetail params={Promise.resolve({ id: "run-1" })} />
          </Suspense>
        </SWRConfig>,
      );
    });

    const overrideBtn = await screen.findByRole("button", {
      name: /^override$/i,
    });
    await userEvent.click(overrideBtn);
    await userEvent.type(
      screen.getByLabelText("Reason"),
      "Re-checked test suite",
    );
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));

    expect(await screen.findByText(/override rejected/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^save$/i })).toBeInTheDocument();
  });
});

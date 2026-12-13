import { describe, expect, it } from "vitest";

import {
  ApiError,
  type CriterionScore,
  type Severity,
  type Modality,
} from "@/lib/api";
import { describeApiError } from "@/components/panels/form";
import { handleListKey } from "@/components/panels/search-list";
import {
  clusterIntegrity,
  diffCriteria,
  diffEvidence,
  diffManifest,
  factsReferencedBy,
  formatBytes,
  formatDuration,
  rankHits,
  scoreMatch,
  signed,
  summariseSteps,
  type IntegrityFinding,
  type SearchHit,
  type StepRow,
} from "@/lib/panels";

function finding(overrides: Partial<IntegrityFinding>): IntegrityFinding {
  return {
    runId: "run-1",
    submissionId: "sub-a",
    learner: "Ada Lovelace",
    key: "integrity.high_similarity",
    severity: "medium",
    summary: "lru.py is 100% similar to another submission.",
    confidence: 0.6,
    matches: [],
    ...overrides,
  };
}

describe("clusterIntegrity", () => {
  it("makes one group out of a chain of pairwise matches", () => {
    const clusters = clusterIntegrity([
      finding({
        submissionId: "sub-a",
        matches: [
          {
            path: "lru.py",
            matched_path: "lru.py",
            matched_submission: "sub-b",
          },
        ],
      }),
      finding({
        submissionId: "sub-b",
        learner: "Grace Hopper",
        runId: "run-2",
        matches: [
          {
            path: "lru.py",
            matched_path: "lru.py",
            matched_submission: "sub-c",
          },
        ],
      }),
    ]);

    expect(clusters).toHaveLength(1);
    expect(
      clusters[0].members.map((member) => member.submissionId).sort(),
    ).toEqual(["sub-a", "sub-b", "sub-c"]);
  });

  it("keeps a name learned from someone else's match", () => {
    const clusters = clusterIntegrity([
      finding({
        key: "integrity.exact_duplicate",
        matches: [
          {
            path: "lru.py",
            matched_path: "lru.py",
            matched_submission: "sub-z",
            matched_learner: "Luca Weber",
          },
        ],
      }),
    ]);

    const named = clusters[0].members.find(
      (member) => member.submissionId === "sub-z",
    );
    expect(named?.learner).toBe("Luca Weber");
    expect(named?.runId).toBeNull();
  });

  it("marks a byte-identical group apart from a merely similar one", () => {
    const [exact] = clusterIntegrity([
      finding({
        key: "integrity.exact_duplicate",
        matches: [
          { path: "a.py", matched_path: "a.py", matched_submission: "sub-b" },
        ],
      }),
    ]);
    const [similar] = clusterIntegrity([
      finding({
        matches: [
          {
            path: "a.py",
            matched_path: "a.py",
            matched_submission: "sub-b",
            similarity: 0.82,
          },
        ],
      }),
    ]);

    expect(exact.exact).toBe(true);
    expect(exact.maxSimilarity).toBe(1);
    expect(similar.exact).toBe(false);
    expect(similar.maxSimilarity).toBeCloseTo(0.82);
  });

  it("drops a submission that matched nothing", () => {
    expect(clusterIntegrity([finding({ matches: [] })])).toHaveLength(0);
  });

  it("gives a group the same id whichever order the evidence arrived in", () => {
    const forwards = clusterIntegrity([
      finding({
        submissionId: "sub-a",
        matches: [
          { path: "a.py", matched_path: "a.py", matched_submission: "sub-b" },
        ],
      }),
    ]);
    const backwards = clusterIntegrity([
      finding({
        submissionId: "sub-b",
        matches: [
          { path: "a.py", matched_path: "a.py", matched_submission: "sub-a" },
        ],
      }),
    ]);

    expect(forwards[0].id).toBe(backwards[0].id);
  });

  it("ranks the biggest group first", () => {
    const clusters = clusterIntegrity([
      finding({
        submissionId: "pair-a",
        matches: [
          { path: "a.py", matched_path: "a.py", matched_submission: "pair-b" },
        ],
      }),
      finding({
        submissionId: "ring-a",
        matches: [
          { path: "b.py", matched_path: "b.py", matched_submission: "ring-b" },
          { path: "b.py", matched_path: "b.py", matched_submission: "ring-c" },
        ],
      }),
    ]);

    expect(clusters[0].members).toHaveLength(3);
    expect(clusters[1].members).toHaveLength(2);
  });
});

function score(overrides: Partial<CriterionScore>): CriterionScore {
  return {
    criterion_key: "correctness",
    criterion_title: "Correctness",
    ratio: 0.8,
    points: 36,
    max_points: 45,
    confidence: 0.87,
    interval: 4,
    disagreement: 0,
    breakdown: { modalities: [], errors: [], blocked: false },
    evidence_ids: [],
    needs_review: false,
    review_reason: "",
    ...overrides,
  };
}

describe("diffCriteria", () => {
  it("puts the criterion that moved most at the top", () => {
    const rows = diffCriteria(
      [
        score({}),
        score({ criterion_key: "docs", criterion_title: "Docs", points: 10 }),
      ],
      [
        score({ points: 36.5 }),
        score({ criterion_key: "docs", criterion_title: "Docs", points: 18 }),
      ],
    );

    expect(rows[0].key).toBe("docs");
    expect(rows[0].pointsDelta).toBeCloseTo(8);
    expect(rows[1].pointsDelta).toBeCloseTo(0.5);
  });

  it("reports a modality only the second run had as new rather than as a fall", () => {
    const modality = (name: Modality, ratio: number) => ({
      modality: name,
      ratio,
      weight: 0.2,
      evidence_count: 3,
      detail: {},
    });

    const [row] = diffCriteria(
      [
        score({
          breakdown: {
            modalities: [modality("static", 0.7)],
            errors: [],
            blocked: false,
          },
        }),
      ],
      [
        score({
          breakdown: {
            modalities: [modality("static", 0.7), modality("execution", 0.9)],
            errors: [],
            blocked: false,
          },
        }),
      ],
    );

    const execution = row.modalities.find(
      (entry) => entry.modality === "execution",
    );
    expect(execution?.left).toBeNull();
    expect(execution?.delta).toBeNull();
    expect(
      row.modalities.find((entry) => entry.modality === "static")?.delta,
    ).toBeCloseTo(0);
  });

  it("keeps a criterion that only one of the runs scored", () => {
    const rows = diffCriteria([], [score({})]);
    expect(rows[0].leftPoints).toBeNull();
    expect(rows[0].rightPoints).toBe(36);
  });
});

function entry(overrides: Partial<Parameters<typeof diffEvidence>[0][number]>) {
  return {
    key: "tests.pass_ratio",
    asset: "lru.py",
    summary: "8 of 10 tests passed",
    confidence: 1,
    severity: "info" as Severity,
    modality: "execution" as Modality,
    ...overrides,
  };
}

describe("diffEvidence", () => {
  it("matches observations on key and file rather than on row id", () => {
    const rows = diffEvidence(
      [entry({})],
      [entry({ summary: "10 of 10 tests passed" })],
    );
    expect(rows).toHaveLength(1);
    expect(rows[0].change).toBe("changed");
  });

  it("separates the same key on two different files", () => {
    const rows = diffEvidence(
      [entry({ asset: "lru.py" })],
      [entry({ asset: "cache.py" })],
    );
    expect(rows.map((row) => row.change).sort()).toEqual([
      "only_left",
      "only_right",
    ]);
  });

  it("does not call a rounding-level confidence wobble a change", () => {
    const rows = diffEvidence(
      [entry({ confidence: 0.8 })],
      [entry({ confidence: 0.802 })],
    );
    expect(rows[0].change).toBe("same");
  });

  it("treats a severity change as a change even when the words match", () => {
    const rows = diffEvidence([entry({})], [entry({ severity: "high" })]);
    expect(rows[0].change).toBe("changed");
  });

  it("sorts differences ahead of the observations that held still", () => {
    const rows = diffEvidence(
      [entry({}), entry({ key: "structure.ci", asset: null })],
      [entry({}), entry({ key: "structure.tests", asset: null })],
    );
    expect(rows[0].change).not.toBe("same");
    expect(rows[rows.length - 1].change).toBe("same");
  });
});

describe("diffManifest", () => {
  it("flags a rubric fingerprint that moved between two runs", () => {
    const rows = diffManifest(
      { rubric: { id: "r", slug: "ds", version: 1, fingerprint: "aaa" } },
      { rubric: { id: "r", slug: "ds", version: 2, fingerprint: "bbb" } },
    );

    const fingerprint = rows.find((row) => row.path === "rubric.fingerprint");
    expect(fingerprint?.same).toBe(false);
    expect(fingerprint?.left).toBe("aaa");
    expect(fingerprint?.right).toBe("bbb");
  });

  it("says an identical configuration is identical, field by field", () => {
    const manifest = { seed: 0, workers: { "code.metrics": "0.2.0" } };
    expect(diffManifest(manifest, manifest).every((row) => row.same)).toBe(
      true,
    );
  });

  it("shows a setting present in only one run rather than hiding it", () => {
    const rows = diffManifest({}, { options: { judges: ["heuristic"] } });
    const option = rows.find((row) => row.path === "options.judges");
    expect(option?.left).toBeNull();
    expect(option?.right).toBe("heuristic");
  });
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
    duration_ms: 100,
    cost_usd: "0.000000",
    tokens_used: 0,
    error: "",
    output: {},
    started_at: "2026-08-28T12:37:44.000Z",
    finished_at: "2026-08-28T12:37:44.100Z",
    ...overrides,
  };
}

describe("summariseSteps", () => {
  it("keeps cache hits out of the mean duration", () => {
    const [stat] = summariseSteps([
      step({ duration_ms: 100 }),
      step({ status: "cached", cache_hit: true, duration_ms: 0 }),
    ]);

    expect(stat.steps).toBe(2);
    expect(stat.cached).toBe(1);
    expect(stat.meanMs).toBe(100);
  });

  it("reports no mean at all when nothing executed", () => {
    const [stat] = summariseSteps([
      step({ status: "cached", cache_hit: true, duration_ms: 0 }),
    ]);
    expect(stat.meanMs).toBe(0);
    expect(stat.cached).toBe(stat.steps);
  });

  it("counts a step that errored without a failed status as a failure", () => {
    const [stat] = summariseSteps([
      step({ error: "sandbox refused to start" }),
    ]);
    expect(stat.failed).toBe(1);
  });

  it("orders workers by the time they actually cost", () => {
    const stats = summariseSteps([
      step({ worker: "quick", duration_ms: 5 }),
      step({ worker: "slow", duration_ms: 900 }),
    ]);
    expect(stats.map((stat) => stat.worker)).toEqual(["slow", "quick"]);
  });
});

describe("search ranking", () => {
  it("prefers a prefix to a match buried in the middle", () => {
    expect(scoreMatch("integrity.exact_duplicate", "int")).toBeGreaterThan(
      scoreMatch("code.max_indent_depth", "int"),
    );
  });

  it("refuses a candidate that does not contain the query at all", () => {
    expect(scoreMatch("tests.passed", "vision")).toBe(-1);
  });

  it("keeps every group represented rather than letting one flood the list", () => {
    const hit = (
      group: SearchHit["group"],
      id: string,
      score: number,
    ): SearchHit => ({
      id,
      group,
      title: id,
      detail: "",
      href: "/",
      score,
    });
    const ranked = rankHits(
      [
        ...Array.from({ length: 20 }, (_, index) =>
          hit("run", `run-${index}`, 90),
        ),
        hit("learner", "Ada", 10),
      ],
      6,
    );

    expect(ranked.filter((row) => row.group === "run")).toHaveLength(6);
    expect(ranked.some((row) => row.group === "learner")).toBe(true);
  });
});

describe("handleListKey", () => {
  it("wraps at both ends so the arrows never dead-end", () => {
    expect(handleListKey("ArrowDown", 2, 3).index).toBe(0);
    expect(handleListKey("ArrowUp", 0, 3).index).toBe(2);
  });

  it("leaves ordinary typing to the browser", () => {
    expect(handleListKey("a", 0, 3).handled).toBe(false);
  });

  it("does nothing at all with an empty list, including on Enter", () => {
    expect(handleListKey("Enter", 0, 0)).toEqual({
      index: 0,
      choose: false,
      handled: false,
    });
  });
});

describe("factsReferencedBy", () => {
  it("finds every fact a rule set reads, so the dry run can be seeded", () => {
    const source = `
- id: readme_present
  assert:
    any:
      - {fact: submission.filenames, contains: README.md}
- id: type_hints
  when:
    - {fact: asset.language, eq: python}
  assert:
    - {fact: evidence.docs.type_hint_coverage, gte: 0.5}
`;
    expect(factsReferencedBy(source)).toEqual([
      "asset.language",
      "evidence.docs.type_hint_coverage",
      "submission.filenames",
    ]);
  });
});

describe("describeApiError", () => {
  it("shows a per-field rejection against the field the server named", () => {
    const described = describeApiError(
      new ApiError("Request failed (400)", 400, {
        slug: ["This field is required."],
        title: ["This field may not be blank."],
      }),
    );

    expect(described.fields).toEqual([
      { field: "slug", messages: ["This field is required."] },
      { field: "title", messages: ["This field may not be blank."] },
    ]);
  });

  it("surfaces a bare list, which is how the rubric freeze is refused", () => {
    const described = describeApiError(
      new ApiError("Request failed (400)", 400, [
        "This rubric has been used to grade and cannot be edited. POST to /versions to create a new version.",
      ]),
    );

    expect(described.message).toMatch(/cannot be edited/);
  });

  it("says plainly when the fault is the server's", () => {
    const described = describeApiError(
      new ApiError("Request failed (500)", 500),
    );
    expect(described.message).toMatch(/unhandled error/);
  });

  it("keeps a detail string exactly as the server wrote it", () => {
    const described = describeApiError(
      new ApiError("Invalid or revoked API key.", 401, {
        detail: "Invalid or revoked API key.",
      }),
    );
    expect(described.message).toBe("Invalid or revoked API key.");
  });
});

describe("formatters", () => {
  it("shows a delta of zero as zero rather than as an absence", () => {
    expect(signed(0)).toBe("0.0");
    expect(signed(1.25)).toBe("+1.3");
    expect(signed(-1.25)).toBe("−1.3");
  });

  it("moves to a coarser unit only once the finer one stops being readable", () => {
    expect(formatDuration(940)).toBe("940ms");
    expect(formatDuration(1500)).toBe("1.5s");
    expect(formatDuration(95_000)).toBe("1m 35s");
    expect(formatBytes(409)).toBe("409 B");
    expect(formatBytes(2048)).toBe("2.0 kB");
  });
});

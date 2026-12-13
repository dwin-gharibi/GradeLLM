import type { CriterionRow, RubricRow } from "./panels";

type SavedCheck = NonNullable<CriterionRow["checks"]>[number];
export type Check = SavedCheck & {
  bonus?: number;
  penalty?: number;
  configText?: string;
};
export type Criterion = Omit<CriterionRow, "checks"> & { checks?: Check[] };

export function levelText(
  level: Criterion["score_anchors"][number] & { label?: string },
) {
  return level.rationale ?? level.label ?? "";
}
export type Band = [string, number];
export type Rubric = Omit<RubricRow, "criteria" | "grade_bands"> & {
  has_runs?: boolean;
  has_rubric_tests?: boolean;
  criteria: Criterion[];
  grade_bands: (Band | RubricRow["grade_bands"][number])[];
};

export const defaultBands: Band[] = [
  ["A", 0.9],
  ["B", 0.8],
  ["C", 0.7],
  ["D", 0.6],
  ["F", 0],
];
export const defaultWeights: Record<string, number> = {
  execution: 0.35,
  rule: 0.25,
  static: 0.15,
  judge: 0.2,
  vision: 0.05,
};
export const modalities: Record<string, string> = {
  execution: "Execution",
  rule: "Rules",
  static: "Static analysis",
  judge: "Judges",
  vision: "Vision",
  human: "Human",
  external: "External",
  derived: "Derived",
};

export const checkTypes: Record<string, string> = {
  judge: "Judge",
  metric: "Metric",
  worker: "Worker",
  rule: "Rule",
};

export const checkDefaults: Record<string, Check["config"]> = {
  judge: { worker: "judge.panel" },
  worker: { worker: "sandbox.tests" },
  metric: { evidence_key: "syntax.valid", operator: "eq", value: true },
  rule: {
    rules: [{ id: "syntax", assert: { fact: "syntax.valid", eq: true } }],
  },
};

export function parseConfig(text: string): Check["config"] | null {
  try {
    const value = JSON.parse(text);
    return value && typeof value === "object" && !Array.isArray(value)
      ? value
      : null;
  } catch {
    return null;
  }
}

export function gradeBands(rubric: Rubric): Band[] {
  return rubric.grade_bands.map((row) =>
    Array.isArray(row) ? row : [row.letter, row.min],
  );
}

export function evidenceShares(criterion: Criterion) {
  let weights = criterion.modality_weights;
  if (!Object.values(weights).some((value) => value > 0))
    weights = defaultWeights;
  const entries = Object.entries(weights).filter(([, value]) => value > 0);
  const total = entries.reduce((sum, [, value]) => sum + value, 0);
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([key, value]) => ({
      key,
      label: modalities[key] || key,
      value: value / total,
    }));
}

export function round(value: number) {
  return Math.round(value * 100) / 100;
}

export function slugify(title: string) {
  return title
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .slice(0, 128)
    .replace(/^-+|-+$/g, "");
}

export function uniqueKey(base: string, taken: string[]) {
  let key = base.slice(0, 128);
  for (let i = 2; taken.includes(key); i++) {
    const suffix = "-" + i;
    key = base.slice(0, 128 - suffix.length) + suffix;
  }
  return key;
}

let serial = 0;
export const localId = () => "draft-" + ++serial;

export function newCheck(type: string, taken: string[]): Check {
  return {
    id: localId(),
    key: uniqueKey(type, taken),
    check_type: type,
    title: "",
    weight: 1,
    bonus: 0,
    penalty: 0,
    config: checkDefaults[type],
    is_blocking: false,
  };
}

export function newCriterion(taken: string[], weight: number): Criterion {
  return {
    id: localId(),
    key: uniqueKey("criterion", taken),
    order: taken.length,
    title: "",
    description: "",
    weight,
    is_critical: false,
    is_optional: false,
    applies_to_kinds: [],
    judge_prompt: "",
    score_anchors: [],
    modality_weights: { judge: 1 },
    checks: [newCheck("judge", [])],
  };
}

export const templates = {
  blank: {
    title: "Blank rubric",
    description: "Start with one criterion and your own point scale.",
    rows: [],
  },
  writing: {
    title: "Research essay",
    description: "Argument, supporting evidence and structure",
    rows: [
      [
        "Argument",
        40,
        "State a clear claim and address competing interpretations.",
      ],
      [
        "Evidence",
        35,
        "Connect each claim to credible sources and cite them accurately.",
      ],
      [
        "Structure",
        25,
        "Guide readers from the opening question to a supported conclusion.",
      ],
    ],
  },
  project: {
    title: "Software project",
    description: "Correctness, code quality and documentation",
    rows: [
      [
        "Correctness",
        50,
        "Meet the specification and handle invalid inputs and edge cases.",
      ],
      [
        "Code quality",
        30,
        "Use clear names, small functions and appropriate abstractions.",
      ],
      [
        "Documentation",
        20,
        "Show how to install, run and test the submission.",
      ],
    ],
  },
  presentation: {
    title: "Presentation",
    description: "Content, visual communication and delivery",
    rows: [
      ["Content", 45, "Explain the topic accurately with concrete examples."],
      [
        "Visual communication",
        30,
        "Use readable labels and graphics that support the main point.",
      ],
      ["Delivery", 25, "Use a pace and sequence the audience can follow."],
    ],
  },
} as const;

export function fromTemplate(
  key: keyof typeof templates,
  slugs: string[],
): Rubric {
  const template = templates[key];
  const title = key === "blank" ? "" : template.title;
  const criteria = template.rows.map(([name, points, description]) => ({
    ...newCriterion([], points),
    title: name,
    key: slugify(name),
    description,
    score_anchors: [
      { score: points, rationale: description },
      {
        score: 0,
        rationale: "The submission gives no evidence of this skill.",
      },
    ],
  }));
  return {
    id: "",
    version: 1,
    title,
    description: "",
    fingerprint: "",
    created_at: "",
    slug: title ? uniqueKey(slugify(title), slugs) : "",
    total_points: 100,
    total_weight: 100,
    pass_threshold: 0.6,
    voting_strategy: "weighted",
    judge_mode: "balanced",
    review_confidence_threshold: 0.6,
    review_disagreement_threshold: 0.25,
    grade_bands: [],
    is_default: false,
    is_locked: false,
    criteria: criteria.length ? criteria : [newCriterion([], 100)],
  };
}

export function allocated(rows: Criterion[]) {
  return round(
    rows.reduce((sum, row) => sum + (row.is_optional ? 0 : row.weight || 0), 0),
  );
}

export function splitPoints(rows: Criterion[], total: number): Criterion[] {
  const count = rows.filter((c) => !c.is_optional).length;
  const cents = Math.round(total * 100);
  let remainder = cents % count;
  return rows.map((row) => {
    if (row.is_optional) return row;
    const weight =
      (Math.floor(cents / count) + (remainder-- > 0 ? 1 : 0)) / 100;
    return {
      ...row,
      weight,
      score_anchors: row.score_anchors.map((level) => ({
        ...level,
        score:
          row.weight > 0
            ? round((level.score * weight) / row.weight)
            : level.score,
      })),
    };
  });
}

function valid(value: number, max = Infinity) {
  return Number.isFinite(value) && value >= 0 && value <= max;
}

export function draftIssues(draft: Rubric, slugs: string[] = []): string[] {
  const issues: string[] = [];
  const keyPattern = /^[a-zA-Z0-9_-]{1,128}$/;
  if (!draft.title.trim()) issues.push("Name your rubric.");
  if (!keyPattern.test(draft.slug))
    issues.push("Use letters, numbers, dashes or underscores for the slug.");
  if (!draft.id && slugs.includes(draft.slug))
    issues.push("Choose a unique rubric slug.");
  if (!valid(draft.total_points) || draft.total_points === 0)
    issues.push("Set a positive point total.");
  if (
    ![
      draft.pass_threshold,
      draft.review_confidence_threshold,
      draft.review_disagreement_threshold,
    ].every((value) => valid(value, 1))
  )
    issues.push(
      "Keep the pass mark and review thresholds between 0% and 100%.",
    );
  const bands = gradeBands(draft);
  if (
    bands.some(
      ([label, min], i) =>
        !label.trim() || !valid(min, 1) || (i > 0 && bands[i - 1][1] <= min),
    )
  ) {
    issues.push(
      "Label each grade and order the percentages from highest to lowest.",
    );
  }
  if (!draft.criteria.some((row) => !row.is_optional))
    issues.push("Add a required criterion.");
  else if (Math.abs(allocated(draft.criteria) - draft.total_points) > 0.01) {
    issues.push("Match the required points to the rubric total.");
  }
  const keys = new Set<string>();
  draft.criteria.forEach((row, index) => {
    const title = row.title.trim() || "Criterion " + (index + 1);
    if (!row.title.trim()) issues.push("Name criterion " + (index + 1) + ".");
    if (keys.has(row.key) || !keyPattern.test(row.key))
      issues.push("Choose a unique key for " + title + ".");
    keys.add(row.key);
    if (!valid(row.weight) || (!row.weight && !row.is_optional))
      issues.push("Set points for " + title + ".");
    if (
      row.score_anchors.some(
        (level) => !valid(level.score, row.weight) || !levelText(level).trim(),
      )
    ) {
      issues.push(
        "Give each level in " +
          title +
          " a description and a score within its point range.",
      );
    }
    if (!Object.values(row.modality_weights).every((weight) => valid(weight))) {
      issues.push("Use nonnegative evidence weights for " + title + ".");
    }
    const checks = new Set<string>();
    for (const check of row.checks ?? []) {
      if (checks.has(check.key) || !keyPattern.test(check.key))
        issues.push("Choose unique check keys in " + title + ".");
      checks.add(check.key);
      if (check.configText !== undefined && !parseConfig(check.configText))
        issues.push("Fix the JSON for " + title + " · " + check.key + ".");
      if (
        ![check.weight, check.bonus ?? 0, check.penalty ?? 0].every((value) =>
          valid(value),
        )
      ) {
        issues.push("Use nonnegative check values in " + title + ".");
      }
    }
  });
  return issues;
}

export function rubricPayload(draft: Rubric) {
  return {
    ...(!draft.id && { slug: draft.slug }),
    title: draft.title.trim(),
    description: draft.description,
    total_points: draft.total_points,
    pass_threshold: draft.pass_threshold,
    review_confidence_threshold: draft.review_confidence_threshold,
    review_disagreement_threshold: draft.review_disagreement_threshold,
    judge_mode: draft.judge_mode,
    voting_strategy: draft.voting_strategy,
    grade_bands: gradeBands(draft),
    criteria: draft.criteria.map((row, order) => ({
      key: row.key,
      title: row.title.trim(),
      description: row.description,
      order,
      weight: row.weight,
      applies_to_kinds: row.applies_to_kinds,
      modality_weights: row.modality_weights,
      is_critical: row.is_critical,
      is_optional: row.is_optional,
      judge_prompt: row.judge_prompt,
      score_anchors: row.score_anchors,
      checks:
        row.checks?.map((check, index) => ({
          key: check.key,
          title: check.title,
          check_type: check.check_type,
          weight: check.weight,
          bonus: check.bonus ?? 0,
          penalty: check.penalty ?? 0,
          is_blocking: check.is_blocking,
          order: index,
          config: check.config,
        })) ?? [],
    })),
  };
}

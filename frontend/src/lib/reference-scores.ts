export type ReferencePair = {
  submission: string;
  baseline: { percentage: number | null; run_id: string };
  candidate: { percentage: number | null; run_id: string };
};
export type Marks = Record<string, string>;
const format = "gradellm.references.v1";
const valid = (n: unknown): n is number =>
  typeof n === "number" && Number.isFinite(n) && n >= 0 && n <= 100;

export function percent(input: string) {
  const number = Number(input);
  return /^(?:\d+(?:\.\d*)?|\.\d+)$/.test(input.trim()) && valid(number)
    ? number
    : null;
}

export function references(pipeline: string, marks: Marks, tolerance: number) {
  return {
    format,
    pipeline,
    tolerance,
    scores: Object.entries(marks).flatMap(([submission, score]) => {
      const percentage = percent(score);
      return percentage === null ? [] : [{ submission, percentage }];
    }),
  };
}

export function readReferences(
  text: string,
  pipeline: string,
  pairs: ReferencePair[],
) {
  const file: unknown = JSON.parse(text);
  if (
    !file ||
    typeof file !== "object" ||
    !("format" in file) ||
    file.format !== format ||
    !("scores" in file) ||
    !Array.isArray(file.scores) ||
    file.scores.length < 1 ||
    file.scores.length > 100 ||
    !("tolerance" in file) ||
    !valid(file.tolerance)
  )
    throw Error("Choose a GradeLLM reference file with 1–100 marks.");
  if (!("pipeline" in file) || file.pipeline !== pipeline)
    throw Error("This file belongs to a different pipeline.");
  const allowed = new Set(pairs.map((p) => p.submission));
  const marks: Marks = {};
  for (const row of file.scores) {
    if (
      !row ||
      typeof row.submission !== "string" ||
      !allowed.has(row.submission)
    )
      throw Error(
        "A submission is outside this comparison. Check the versions and matched inputs.",
      );
    if (Object.hasOwn(marks, row.submission) || !valid(row.percentage))
      throw Error("Use one mark from 0 to 100 per submission.");
    marks[row.submission] = String(row.percentage);
  }
  return { marks, tolerance: String(file.tolerance) };
}

function error(score: number | null, mark: number | null) {
  return score === null || mark === null
    ? null
    : Math.round((score - mark) * 1e8) / 1e8;
}
export function evaluateReferences(
  pairs: ReferencePair[],
  marks: Marks,
  tolerance: number,
) {
  const rows = pairs.map(({ submission, baseline, candidate }) => {
    const reference = percent(marks[submission] ?? "");
    return {
      submission,
      reference,
      baseline: error(baseline.percentage, reference),
      candidate: error(candidate.percentage, reference),
    };
  });
  const paired = rows.filter(
    (r): r is typeof r & { baseline: number; candidate: number } =>
      r.baseline !== null && r.candidate !== null,
  );
  function metrics(which: "baseline" | "candidate") {
    if (!paired.length) return null;
    const errors = paired.map((r) => r[which]);
    const mean = (a: number[]) => a.reduce((sum, n) => sum + n, 0) / a.length;
    return {
      meanAbsoluteError: mean(errors.map(Math.abs)),
      bias: mean(errors),
      within: errors.filter((n) => Math.abs(n) <= tolerance).length,
    };
  }
  return {
    rows,
    count: paired.length,
    marked: rows.filter((r) => r.reference !== null).length,
    baseline: metrics("baseline"),
    candidate: metrics("candidate"),
  };
}

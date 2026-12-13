export type TestStatus = "Passed" | "Failed" | "Skipped";

export interface TestCase {
  name: string;
  status: TestStatus;
  suite: string;
  detail?: string;
  duration_ms?: number;
  exit_code?: number;
  points?: number;
  awarded?: number;
  stdout?: string;
  stderr?: string;
  hidden?: boolean;
  timed_out?: boolean;
  criterion?: string;
  cached?: boolean;
}

export interface RunEvidence {
  judge?: string;
  producer?: string;
  id: string;
  key: string;
  kind: string;
  criterion_key: string | null;
  summary: string;
  value: Partial<TestCase> & {
    value?: number;
    key?: string;
    passed?: boolean;
    skipped?: boolean;
    judge?: string;
    score?: number;
    max_score?: number;
    reasoning?: string;
  };
  artifacts: {
    jpeg?: string;
    action?: { action: string };
    transcript?: Array<{ tool: string; result?: string; ok?: boolean }>;
    command?: string;
    exit_code?: number;
    stdout?: string;
    stderr?: string;
  };
  confidence: number;
  cache_hit: boolean;
  tokens_used: number;
  cost_usd: string;
}

export function reportedCases(output: string): TestCase[] {
  const cases: TestCase[] = [];
  for (const line of output.split(/\r?\n/)) {
    const clean = line
      .replace(/\u001b\[[0-9;]*m/g, "")
      .trim()
      .slice(0, 1500);
    const match =
      clean.match(
        /^(.+?::.+?)\s+(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b/,
      ) ??
      clean.match(
        /^(.+?) \.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success|ignored|FAILED)\b/,
      );
    if (!match) continue;
    const [, name, marker] = match;
    const status = /^(ok|PASSED)$/.test(marker)
      ? "Passed"
      : /^(skipped|SKIPPED|XFAIL|XPASS|expected failure|ignored)$/.test(marker)
        ? "Skipped"
        : "Failed";
    cases.push({ name, status, suite: "Submission tests" });
  }
  return cases;
}

export function definedCases(rows: RunEvidence[]): TestCase[] {
  return rows
    .filter((row) => row.key.startsWith("tests.defined.case."))
    .map((row) => {
      const value = row.value;
      const hidden = !!value.hidden;
      return {
        ...value,
        hidden,
        stdout: hidden ? undefined : value.stdout,
        stderr: hidden ? undefined : value.stderr,
        name: hidden ? "Hidden test" : (value.key ?? row.key),
        suite: value.suite || row.key.split(".")[3],
        status: value.skipped ? "Skipped" : value.passed ? "Passed" : "Failed",
        detail: hidden ? "The test input and output are private." : row.summary,
        criterion: row.criterion_key ?? undefined,
        cached: row.cache_hit,
      };
    });
}

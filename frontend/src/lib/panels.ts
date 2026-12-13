import {
  request,
  type CriterionScore,
  type Modality,
  type RubricDetail,
  type Run,
  type Severity,
} from "@/lib/api";

export interface LearnerRow {
  id: string;
  display_name: string;
  email: string;
  external_ids: Record<string, string>;
  metadata: Record<string, unknown>;
}

export interface AssetRow {
  id: string;
  path: string;
  kind: string;
  mime_type: string;
  language: string;
  size_bytes: number;
  content_hash: string;
  detected: {
    is_rtl?: boolean;
    scripts?: string[];
    frameworks?: string[];
    text_language?: string;
    detection_confidence?: number;
  };
  metadata: Record<string, unknown>;
}

export interface SubmissionRow {
  id: string;
  assignment: string;
  learner: LearnerRow | null;
  source: string;
  external_ref: string;
  submitted_at: string;
  attempt: number;
  metadata: Record<string, unknown>;
  assets: AssetRow[];
  asset_count: number;
  is_late: boolean;
  created_at: string;
}

export type StepStatus =
  | "pending"
  | "ready"
  | "running"
  | "succeeded"
  | "cached"
  | "failed"
  | "skipped";

export interface StepRow {
  id: string;
  worker: string;
  worker_version: string;
  label: string;
  status: StepStatus;
  cache_hit: boolean;
  attempts: number;
  duration_ms: number;
  cost_usd: string;
  tokens_used: number;
  error: string;
  output: Record<string, unknown>;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunPlan {
  step_count: number;
  by_worker: Record<string, number>;
  estimated_duration_s: number;
  missing_workers: string[];
  unavailable_workers: string[];
  notes: string[];
}

export interface RunManifest {
  schema?: number;
  seed?: number;
  rubric?: { id: string; slug: string; version: number; fingerprint: string };
  options?: Record<string, unknown>;
  workers?: Record<string, string>;
  judges?: Record<string, string>;
}

export interface EvidenceRow {
  id: string;
  kind: string;
  modality: Modality;
  severity: Severity;
  key: string;
  summary: string;
  value: Record<string, unknown>;
  normalized_value: number;
  confidence: number;
  weight: number;
  producer: string;
  producer_version: string;
  locator: Record<string, unknown>;
  artifacts: { matches?: IntegrityMatch[] } & Record<string, unknown>;
  asset_path: string | null;
  criterion_key: string | null;
  duration_ms: number;
  cost_usd: string;
  created_at: string;
}

export interface IntegrityMatch {
  path: string;
  matched_path: string;
  matched_submission: string;
  matched_learner?: string;
  similarity?: number;
}

export interface Portfolio {
  learner: { id: string; name: string };
  submissions: number;
  timeline: Array<{
    run_id: string;
    assignment: string;
    at: string;
    percentage: number;
    letter: string;
    passed: boolean;
    confidence: number;
  }>;
  skills: Array<{
    criterion: string;
    samples: number;
    first: number;
    latest: number;
    best: number;
    mean: number;
    trend: number;
  }>;
  improving: string[];
  declining: string[];
  weakest: string[];
}

export interface CohortCriterion {
  criterion: string;
  title: string;
  n: number;
  mean: number;
  median: number;
  stddev: number;
  min: number;
  max: number;
  mean_confidence: number;
  mean_disagreement: number;
  review_rate: number;
}

export interface CommonMistake {
  key: string;
  count: number;
  affected_share: number;
  example: string;
  severity: Severity;
}

export interface CohortAnalytics {
  assignment: string;
  title: string;
  submissions: number;
  graded: number;
  mean_percentage: number | null;
  median_percentage: number | null;
  stddev_percentage: number | null;
  pass_rate: number | null;
  grade_distribution: Record<string, number>;
  criteria: CohortCriterion[];
  hardest_criteria: Array<{
    criterion: string;
    title: string;
    mean_ratio: number;
    submissions: number;
  }>;
  score_histogram: Array<{
    lower: number;
    upper: number;
    label: string;
    count: number;
  }>;
  most_contested_criteria: string[];
  common_mistakes: CommonMistake[];
}

export interface CriterionRow {
  id: string;
  key: string;
  title: string;
  description: string;
  weight: number;
  order: number;
  applies_to_kinds: string[];
  modality_weights: Record<string, number>;
  judge_prompt: string;
  score_anchors: Array<{ score: number; rationale: string }>;
  is_critical: boolean;
  is_optional: boolean;
  checks?: Array<{
    id: string;
    key: string;
    check_type: string;
    title: string;
    config: Record<string, unknown>;
    weight: number;
    is_blocking: boolean;
  }>;
}

export interface RubricRow {
  is_pipeline?: boolean;
  id: string;
  slug: string;
  version: number;
  title: string;
  description: string;
  total_points: number;
  pass_threshold: number;
  judge_mode: string;
  voting_strategy: string;
  review_confidence_threshold: number;
  review_disagreement_threshold: number;
  grade_bands: Array<{ letter: string; min: number }>;
  fingerprint: string;
  is_locked: boolean;
  is_default: boolean;
  criteria: CriterionRow[];
  total_weight: number;
  created_at: string;
}

export interface AssignmentRow {
  id: string;
  slug: string;
  title: string;
  description: string;
  instructions: string;
  default_rubric: string | null;
  due_at: string | null;
  late_penalty_per_day: number;
  metadata: Record<string, unknown>;
}

export interface ConnectorInfo {
  name: string;
  title: string;
  version: string;
  is_source: boolean;
  is_sink: boolean;
  events: string[];
  required_config: string[];
  supports_webhook: boolean;
}

export interface RuleSetRow {
  id: string;
  slug: string;
  version: number;
  title: string;
  description: string;
  source: string;
  applies_to_kinds: string[];
  is_active: boolean;
  rule_count: number;
  created_at: string;
}

export interface RuleOutcome {
  id: string;
  applicable: boolean;
  passed: boolean;
  message: string;
  detail: Record<string, unknown>;
}

export async function fetchAll<T>(
  paths: string[],
  concurrency = 6,
): Promise<Array<T | null>> {
  const results = new Array<T | null>(paths.length).fill(null);
  let cursor = 0;

  async function worker(): Promise<void> {
    for (;;) {
      const index = cursor++;
      if (index >= paths.length) return;
      try {
        results[index] = await request<T>(paths[index]);
      } catch {
        results[index] = null;
      }
    }
  }

  await Promise.all(
    Array.from({ length: Math.min(concurrency, paths.length) }, worker),
  );
  return results;
}

export interface IntegrityFinding {
  runId: string;
  submissionId: string;
  learner: string;
  key: string;
  severity: Severity;
  summary: string;
  confidence: number;
  matches: IntegrityMatch[];
}

export interface IntegrityCluster {
  id: string;
  members: Array<{
    submissionId: string;
    learner: string;
    runId: string | null;
  }>;
  files: Array<{ path: string; occurrences: number; exact: boolean }>;
  exact: boolean;
  maxSimilarity: number;
  findings: number;
}

export function clusterIntegrity(
  findings: IntegrityFinding[],
): IntegrityCluster[] {
  const parent = new Map<string, string>();

  const find = (node: string): string => {
    let root = parent.get(node) ?? node;
    if (root === node) {
      parent.set(node, node);
      return node;
    }
    root = find(root);
    parent.set(node, root);
    return root;
  };

  const union = (a: string, b: string): void => {
    const rootA = find(a);
    const rootB = find(b);
    if (rootA === rootB) return;
    if (rootA < rootB) parent.set(rootB, rootA);
    else parent.set(rootA, rootB);
  };

  const names = new Map<string, string>();
  const runs = new Map<string, string>();

  for (const finding of findings) {
    find(finding.submissionId);
    if (finding.learner) names.set(finding.submissionId, finding.learner);
    runs.set(finding.submissionId, finding.runId);
    for (const match of finding.matches) {
      union(finding.submissionId, match.matched_submission);
      if (match.matched_learner) {
        names.set(match.matched_submission, match.matched_learner);
      }
    }
  }

  const groups = new Map<string, IntegrityCluster>();

  for (const node of parent.keys()) {
    const root = find(node);
    let cluster = groups.get(root);
    if (!cluster) {
      cluster = {
        id: root,
        members: [],
        files: [],
        exact: false,
        maxSimilarity: 0,
        findings: 0,
      };
      groups.set(root, cluster);
    }
    cluster.members.push({
      submissionId: node,
      learner: names.get(node) ?? "",
      runId: runs.get(node) ?? null,
    });
  }

  const fileTallies = new Map<
    string,
    Map<string, { count: number; exact: boolean }>
  >();

  for (const finding of findings) {
    const root = find(finding.submissionId);
    const cluster = groups.get(root);
    if (!cluster) continue;
    cluster.findings += 1;
    const exact = finding.key === "integrity.exact_duplicate";
    if (exact) cluster.exact = true;

    let tally = fileTallies.get(root);
    if (!tally) {
      tally = new Map();
      fileTallies.set(root, tally);
    }
    for (const match of finding.matches) {
      const entry = tally.get(match.path) ?? { count: 0, exact: false };
      entry.count += 1;
      entry.exact = entry.exact || exact;
      tally.set(match.path, entry);
      const similarity = exact ? 1 : (match.similarity ?? 0);
      cluster.maxSimilarity = Math.max(cluster.maxSimilarity, similarity);
    }
  }

  for (const [root, tally] of fileTallies) {
    const cluster = groups.get(root);
    if (!cluster) continue;
    cluster.files = [...tally.entries()]
      .map(([path, entry]) => ({
        path,
        occurrences: entry.count,
        exact: entry.exact,
      }))
      .sort(
        (a, b) => b.occurrences - a.occurrences || a.path.localeCompare(b.path),
      );
  }

  return [...groups.values()]
    .map((cluster) => ({
      ...cluster,
      members: [...cluster.members].sort(
        (a, b) =>
          Number(Boolean(b.learner)) - Number(Boolean(a.learner)) ||
          a.learner.localeCompare(b.learner) ||
          a.submissionId.localeCompare(b.submissionId),
      ),
    }))
    .filter((cluster) => cluster.members.length > 1)
    .sort(
      (a, b) =>
        b.members.length - a.members.length ||
        Number(b.exact) - Number(a.exact) ||
        a.id.localeCompare(b.id),
    );
}

export interface ModalityDelta {
  modality: Modality;
  left: number | null;
  right: number | null;
  delta: number | null;
  weight: number;
  leftEvidence: number;
  rightEvidence: number;
}

export interface CriterionDelta {
  key: string;
  title: string;
  leftPoints: number | null;
  rightPoints: number | null;
  maxPoints: number;
  pointsDelta: number;
  leftRatio: number | null;
  rightRatio: number | null;
  confidenceDelta: number;
  modalities: ModalityDelta[];
}

export function diffCriteria(
  left: CriterionScore[],
  right: CriterionScore[],
): CriterionDelta[] {
  const byKey = new Map<
    string,
    { left?: CriterionScore; right?: CriterionScore }
  >();
  for (const score of left) {
    byKey.set(score.criterion_key, {
      ...byKey.get(score.criterion_key),
      left: score,
    });
  }
  for (const score of right) {
    byKey.set(score.criterion_key, {
      ...byKey.get(score.criterion_key),
      right: score,
    });
  }

  const rows: CriterionDelta[] = [];
  for (const [key, pair] of byKey) {
    const modalities = new Map<Modality, ModalityDelta>();
    for (const entry of pair.left?.breakdown?.modalities ?? []) {
      modalities.set(entry.modality, {
        modality: entry.modality,
        left: entry.ratio,
        right: null,
        delta: null,
        weight: entry.weight,
        leftEvidence: entry.evidence_count,
        rightEvidence: 0,
      });
    }
    for (const entry of pair.right?.breakdown?.modalities ?? []) {
      const existing = modalities.get(entry.modality);
      if (existing) {
        existing.right = entry.ratio;
        existing.delta = entry.ratio - (existing.left ?? 0);
        existing.rightEvidence = entry.evidence_count;
        existing.weight = Math.max(existing.weight, entry.weight);
      } else {
        modalities.set(entry.modality, {
          modality: entry.modality,
          left: null,
          right: entry.ratio,
          delta: null,
          weight: entry.weight,
          leftEvidence: 0,
          rightEvidence: entry.evidence_count,
        });
      }
    }

    rows.push({
      key,
      title: pair.left?.criterion_title ?? pair.right?.criterion_title ?? key,
      leftPoints: pair.left?.points ?? null,
      rightPoints: pair.right?.points ?? null,
      maxPoints: pair.left?.max_points ?? pair.right?.max_points ?? 0,
      pointsDelta: (pair.right?.points ?? 0) - (pair.left?.points ?? 0),
      leftRatio: pair.left?.ratio ?? null,
      rightRatio: pair.right?.ratio ?? null,
      confidenceDelta:
        (pair.right?.confidence ?? 0) - (pair.left?.confidence ?? 0),
      modalities: [...modalities.values()].sort((a, b) => b.weight - a.weight),
    });
  }

  return rows.sort(
    (a, b) =>
      Math.abs(b.pointsDelta) - Math.abs(a.pointsDelta) ||
      a.key.localeCompare(b.key),
  );
}

export type EvidenceChange = "only_left" | "only_right" | "changed" | "same";

export interface EvidenceDelta {
  key: string;
  asset: string | null;
  change: EvidenceChange;
  left: { summary: string; confidence: number; severity: Severity } | null;
  right: { summary: string; confidence: number; severity: Severity } | null;
  modality: Modality;
}

interface TimelineLike {
  key: string;
  asset: string | null;
  summary: string;
  confidence: number;
  severity: Severity;
  modality: Modality;
}

export function diffEvidence(
  left: TimelineLike[],
  right: TimelineLike[],
): EvidenceDelta[] {
  const identity = (row: TimelineLike) => `${row.key}\u0000${row.asset ?? ""}`;
  const leftBy = new Map(left.map((row) => [identity(row), row]));
  const rightBy = new Map(right.map((row) => [identity(row), row]));

  const rows: EvidenceDelta[] = [];
  for (const [id, row] of leftBy) {
    const other = rightBy.get(id);
    if (!other) {
      rows.push({
        key: row.key,
        asset: row.asset,
        change: "only_left",
        left: pick(row),
        right: null,
        modality: row.modality,
      });
      continue;
    }
    const changed =
      row.summary !== other.summary ||
      Math.abs(row.confidence - other.confidence) > 0.005 ||
      row.severity !== other.severity;
    rows.push({
      key: row.key,
      asset: row.asset,
      change: changed ? "changed" : "same",
      left: pick(row),
      right: pick(other),
      modality: row.modality,
    });
  }
  for (const [id, row] of rightBy) {
    if (leftBy.has(id)) continue;
    rows.push({
      key: row.key,
      asset: row.asset,
      change: "only_right",
      left: null,
      right: pick(row),
      modality: row.modality,
    });
  }

  const rank: Record<EvidenceChange, number> = {
    only_left: 0,
    only_right: 1,
    changed: 2,
    same: 3,
  };
  return rows.sort(
    (a, b) => rank[a.change] - rank[b.change] || a.key.localeCompare(b.key),
  );
}

function pick(row: TimelineLike) {
  return {
    summary: row.summary,
    confidence: row.confidence,
    severity: row.severity,
  };
}

export interface ManifestDelta {
  path: string;
  left: string | null;
  right: string | null;
  same: boolean;
}

export function diffManifest(
  left: RunManifest,
  right: RunManifest,
): ManifestDelta[] {
  const flatten = (
    value: unknown,
    prefix: string,
    into: Map<string, string>,
  ) => {
    if (value === null || value === undefined) {
      into.set(prefix, "—");
      return;
    }
    if (typeof value === "object" && !Array.isArray(value)) {
      for (const [key, child] of Object.entries(
        value as Record<string, unknown>,
      )) {
        flatten(child, prefix ? `${prefix}.${key}` : key, into);
      }
      return;
    }
    into.set(prefix, Array.isArray(value) ? value.join(", ") : String(value));
  };

  const leftFlat = new Map<string, string>();
  const rightFlat = new Map<string, string>();
  flatten(left, "", leftFlat);
  flatten(right, "", rightFlat);

  const paths = [...new Set([...leftFlat.keys(), ...rightFlat.keys()])].sort();
  return paths.map((path) => {
    const a = leftFlat.get(path) ?? null;
    const b = rightFlat.get(path) ?? null;
    return { path, left: a, right: b, same: a === b };
  });
}

export interface WorkerStat {
  worker: string;
  steps: number;
  cached: number;
  failed: number;
  retried: number;
  totalMs: number;
  meanMs: number;
  slowestMs: number;
  costUsd: number;
  tokens: number;
}

export function summariseSteps(steps: StepRow[]): WorkerStat[] {
  const byWorker = new Map<string, WorkerStat>();

  for (const step of steps) {
    let stat = byWorker.get(step.worker);
    if (!stat) {
      stat = {
        worker: step.worker,
        steps: 0,
        cached: 0,
        failed: 0,
        retried: 0,
        totalMs: 0,
        meanMs: 0,
        slowestMs: 0,
        costUsd: 0,
        tokens: 0,
      };
      byWorker.set(step.worker, stat);
    }
    stat.steps += 1;
    if (step.cache_hit || step.status === "cached") stat.cached += 1;
    if (step.status === "failed" || step.error) stat.failed += 1;
    if (step.attempts > 1) stat.retried += 1;
    stat.totalMs += step.duration_ms;
    stat.slowestMs = Math.max(stat.slowestMs, step.duration_ms);
    stat.costUsd += Number(step.cost_usd) || 0;
    stat.tokens += step.tokens_used;
  }

  for (const stat of byWorker.values()) {
    const executed = stat.steps - stat.cached;
    stat.meanMs = executed > 0 ? stat.totalMs / executed : 0;
  }

  return [...byWorker.values()].sort(
    (a, b) =>
      b.totalMs - a.totalMs ||
      b.steps - a.steps ||
      a.worker.localeCompare(b.worker),
  );
}

export type SearchGroup =
  "run" | "learner" | "assignment" | "rubric" | "evidence";

export interface SearchHit {
  id: string;
  group: SearchGroup;
  title: string;
  detail: string;
  href: string;
  score: number;
}

export function scoreMatch(haystack: string, needle: string): number {
  if (!needle) return 0;
  const text = haystack.toLowerCase();
  const query = needle.toLowerCase();
  const at = text.indexOf(query);
  if (at < 0) return -1;
  const positionBonus = at === 0 ? 100 : Math.max(0, 40 - at);
  const lengthBonus = Math.max(0, 30 - (text.length - query.length));
  return positionBonus + lengthBonus;
}

export function rankHits(hits: SearchHit[], limitPerGroup = 6): SearchHit[] {
  const order: SearchGroup[] = [
    "run",
    "learner",
    "assignment",
    "rubric",
    "evidence",
  ];
  const kept: SearchHit[] = [];
  for (const group of order) {
    kept.push(
      ...hits
        .filter((hit) => hit.group === group)
        .sort((a, b) => b.score - a.score || a.title.localeCompare(b.title))
        .slice(0, limitPerGroup),
    );
  }
  return kept;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} kB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

export function signed(value: number, digits = 1): string {
  if (Math.abs(value) < 10 ** -digits / 2) return `0.0`.slice(0, digits + 2);
  return `${value > 0 ? "+" : "−"}${Math.abs(value).toFixed(digits)}`;
}

export const RUNNING_STATUSES = [
  "pending",
  "detecting",
  "running",
  "aggregating",
] as const;

export interface AssignmentWrite {
  slug: string;
  title: string;
  description?: string;
  instructions?: string;
  default_rubric?: string | null;
  due_at?: string | null;
  late_penalty_per_day?: number;
}

export interface LearnerWrite {
  display_name: string;
  email?: string;
  external_ids?: Record<string, string>;
}

export interface RuleSetWrite {
  slug?: string;
  title?: string;
  description?: string;
  source?: string;
  is_active?: boolean;
  applies_to_kinds?: string[];
}

export interface RubricWrite {
  title?: string;
  description?: string;
  total_points?: number;
  pass_threshold?: number;
  judge_mode?: string;
  voting_strategy?: string;
  review_confidence_threshold?: number;
  review_disagreement_threshold?: number;
  is_default?: boolean;
}

export interface SubmissionWrite {
  assignment: string;
  learner_name?: string;
  learner_email?: string;
  external_learner_id?: string;
  source?: string;
  external_ref?: string;
  files: Array<{ path: string; content: string }>;
  auto_evaluate?: boolean;
  rubric_slug?: string;
}

export const write = {
  createAssignment: (body: AssignmentWrite) =>
    request<{ id: string }>("/assignments/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateAssignment: (id: string, body: Partial<AssignmentWrite>) =>
    request<{ id: string }>(`/assignments/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteAssignment: (id: string) =>
    request<void>(`/assignments/${id}/`, { method: "DELETE" }),

  createLearner: (body: LearnerWrite) =>
    request<LearnerRow>("/learners/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateLearner: (id: string, body: Partial<LearnerWrite>) =>
    request<LearnerRow>(`/learners/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteLearner: (id: string) =>
    request<void>(`/learners/${id}/`, { method: "DELETE" }),

  createRuleSet: (body: RuleSetWrite) =>
    request<RuleSetRow>("/rule-sets/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateRuleSet: (id: string, body: RuleSetWrite) =>
    request<RuleSetRow>(`/rule-sets/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteRuleSet: (id: string) =>
    request<void>(`/rule-sets/${id}/`, { method: "DELETE" }),

  dryRunRules: (id: string, facts: Record<string, unknown>) =>
    request<{ results: RuleOutcome[] }>(`/rule-sets/${id}/dry_run/`, {
      method: "POST",
      body: JSON.stringify({ facts }),
    }),

  updateRubric: (id: string, body: RubricWrite) =>
    request<RubricDetail>(`/rubrics/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  newRubricVersion: (id: string, overrides: RubricWrite) =>
    request<RubricDetail>(`/rubrics/${id}/versions/`, {
      method: "POST",
      body: JSON.stringify(overrides),
    }),

  submit: (body: SubmissionWrite, uploads: File[] = []) => {
    let payload: BodyInit = JSON.stringify(body);
    if (uploads.length) {
      const form = new FormData();
      const { files, ...fields } = body;
      for (const [key, value] of Object.entries(fields)) {
        if (value !== undefined) form.set(key, String(value));
      }
      if (files.length) form.set("inline_files", JSON.stringify(files));
      for (const file of uploads) form.append("files", file);
      payload = form;
    }
    return request<{
      submission: SubmissionRow;
      evaluation?: {
        started: boolean;
        awaiting_dispatch?: boolean;
        run_id?: string;
        reason?: string;
      };
    }>("/submissions/", { method: "POST", body: payload });
  },

  deleteSubmission: (id: string) =>
    request<void>(`/submissions/${id}/`, { method: "DELETE" }),

  overrideScore: (
    runId: string,
    criterion: string,
    points: number,
    reason: string,
    useForCalibration: boolean,
  ) =>
    request<{ grade: unknown }>(`/runs/${runId}/override/`, {
      method: "POST",
      body: JSON.stringify({
        criterion,
        points,
        reason,
        use_for_calibration: useForCalibration,
      }),
    }),

  evaluate: (submission: string, rubric?: string) =>
    request<{ run: Run; task_id: string }>("/runs/", {
      method: "POST",
      body: JSON.stringify(rubric ? { submission, rubric } : { submission }),
    }),
};

export function factsReferencedBy(source: string): string[] {
  const names = new Set<string>();
  const pattern = /fact:\s*([A-Za-z0-9_.]+)/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(source)) !== null) names.add(match[1]);
  return [...names].sort();
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";
const AUTH_BASE = process.env.NEXT_PUBLIC_AUTH_BASE ?? "/api/auth";

const TOKEN_KEY = "gradellm.token";
const TENANT_KEY = "gradellm.tenant";

function read(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {}
}

function tenant(): string | null {
  return read(TENANT_KEY);
}

function token(): string | null {
  return read(TOKEN_KEY);
}

export const session = {
  token,
  tenant,
  setToken: (value: string | null) => write(TOKEN_KEY, value),
  setTenant: (value: string | null) => write(TENANT_KEY, value),
  clear: () => {
    write(TOKEN_KEY, null);
    write(TENANT_KEY, null);
    if (typeof window !== "undefined")
      window.dispatchEvent(new Event("gradellm:signout"));
  },
  isSignedIn: () => Boolean(token()),
};

export async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  const activeTenant = tenant();
  if (activeTenant) headers.set("X-Tenant", activeTenant);

  const activeToken = token();
  if (activeToken) headers.set("Authorization", `Bearer ${activeToken}`);

  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let detail: unknown;
    let message = `Request failed (${response.status})`;
    try {
      detail = await response.json();
      const record = detail as Record<string, unknown>;
      if (typeof record?.detail === "string") message = record.detail;
    } catch {}
    if (response.status === 401 && activeToken && token() === activeToken)
      session.clear();
    throw new ApiError(message, response.status, detail);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const fetcher = <T>(path: string) => request<T>(path);

export type RunStatus =
  | "pending"
  | "detecting"
  | "running"
  | "aggregating"
  | "needs_review"
  | "completed"
  | "failed"
  | "cancelled";

export type EvidenceKind =
  | "metric"
  | "observation"
  | "violation"
  | "satisfaction"
  | "judgment"
  | "artifact"
  | "error"
  | "annotation";

export type Modality =
  | "rule"
  | "static"
  | "execution"
  | "judge"
  | "vision"
  | "external"
  | "human"
  | "derived";

export type Severity = "info" | "low" | "medium" | "high" | "critical";

export interface Grade {
  total_points: number;
  max_points: number;
  percentage: number;
  letter: string;
  passed: boolean;
  confidence: number;
  interval_low: number;
  interval_high: number;
  needs_human_review: boolean;
  review_reasons: string[];
  adjustments: Array<{
    type?: string;
    kind?: string;
    criterion?: string;
    from?: number;
    to?: number;
    reason: string;
    points?: number;
  }>;
  released_at: string | null;
}

export interface CriterionScore {
  criterion_key: string;
  criterion_title: string;
  ratio: number;
  points: number;
  max_points: number;
  confidence: number;
  interval: number;
  disagreement: number;
  penalty_applied?: number;
  bonus_applied?: number;
  breakdown: {
    modalities: Array<{
      modality: Modality;
      ratio: number;
      weight: number;
      evidence_count: number;
      detail: Record<string, unknown>;
    }>;
    errors: string[];
    blocked: boolean;
  };
  evidence_ids: string[];
  needs_review: boolean;
  review_reason: string;
}

export interface Run {
  is_pipeline?: boolean;
  id: string;
  submission: string;
  rubric: string;
  status: RunStatus;
  awaiting_dispatch?: boolean;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  total_cost_usd: string;
  total_tokens: number;
  error: string;
  grade: Grade | null;
  criterion_scores: CriterionScore[];
  progress: { total: number; done: number; ratio: number };
  created_at: string;
}

export interface TimelineEntry {
  id: string;
  at: string;
  producer: string;
  step: string | null;
  kind: EvidenceKind;
  modality: Modality;
  severity: Severity;
  key: string;
  summary: string;
  asset: string | null;
  criterion: string | null;
  confidence: number;
  locator: Record<string, unknown>;
  duration_ms: number;
  cost_usd: string;
  is_deterministic: boolean;
}

export interface FeedbackEntry {
  body: string;
  citations: Array<{
    id: string;
    key: string;
    summary: string;
    kind: string;
    modality: string;
    severity: string;
    locator: Record<string, unknown>;
    producer: string;
  }>;
  importance: number;
  points_impact: number;
  criterion: string | null;
}

export interface Report {
  summary: string;
  language: string;
  is_rtl: boolean;
  released_at: string | null;
  body: {
    grade: {
      points: number;
      max_points: number;
      percentage: number;
      letter: string;
      passed: boolean;
      confidence: number;
      interval: [number, number];
    };
    criteria: CriterionScore[];
    strengths: FeedbackEntry[];
    weaknesses: FeedbackEntry[];
    suggestions: FeedbackEntry[];
    notes: FeedbackEntry[];
    review_reasons: string[];
  };
}

export interface JudgeArena {
  criteria: Array<{
    criterion: string;
    scores: Record<string, number>;
    spread: number;
    range: number;
  }>;
  mean_spread: number;
  most_contested: string | null;
  judges: string[];
}

export interface ReviewItem {
  run_id: string;
  submission_id: string;
  learner: string;
  rubric: string;
  points: number;
  max_points: number;
  confidence: number;
  reasons: string[];
  created_at: string;
}

export interface Stats {
  submissions: number;
  runs: number;
  runs_by_status: Record<string, number>;
  awaiting_review: number;
  mean_confidence: number | null;
  mean_score_pct: number | null;
  assignments: number;
  rubrics: number;
  learners: number;
  flagged_integrity: number;
}

export interface Capabilities {
  workers: Array<{
    name: string;
    version: string;
    scope: string;
    accepts: string[];
    depends_on: string[];
    costs_money: boolean;
  }>;
  judges: Array<{
    name: string;
    model: string;
    version: string;
    available: boolean;
  }>;
  ocr: ProviderStatus[];
  stt: ProviderStatus[];
  tts: ProviderStatus[];
  connectors: Array<{
    name: string;
    title: string;
    is_source: boolean;
    is_sink: boolean;
    supports_webhook: boolean;
  }>;
  rule_operators: string[];
}

export interface ProviderStatus {
  name: string;
  version: string;
  languages: string[];
  available: boolean;
  reason: string;
  handwriting: boolean;
  priority: number;
  costs_money: boolean;
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface HistogramBucket {
  lower: number;
  upper: number;
  label: string;
  count: number;
}

export interface DailyPoint {
  date: string;
  runs: number;
  cost_usd: number;
  mean_confidence: number | null;
  escalated: number;
}

export interface TenantOverview {
  runs: number;
  graded: number;
  mean_percentage: number | null;
  median_percentage: number | null;
  pass_rate: number | null;
  review_rate: number | null;
  mean_confidence: number | null;
  automation_rate: number | null;
  grade_distribution: Record<string, number>;
  score_histogram: HistogramBucket[];
  daily: DailyPoint[];
}

export interface CriterionDifficulty {
  criterion: string;
  title?: string;
  mean_ratio: number;
  submissions: number;
}

export interface AssignmentAnalytics {
  assignment: string;
  submissions: number;
  graded: number;
  mean_percentage: number | null;
  median_percentage: number | null;
  hardest_criteria: CriterionDifficulty[];
  common_mistakes: { key: string; summary: string; learners: number }[];
  score_histogram?: HistogramBucket[];
}

export interface Assignment {
  id: string;
  slug: string;
  title: string;
  description: string;
  default_rubric: string | null;
  due_at: string | null;
  submission_count?: number;
}

export interface RubricCriterion {
  id: string;
  key: string;
  title: string;
  description: string;
  weight: number;
  modality_weights: Record<string, number>;
  applies_to_kinds: string[];
  is_critical: boolean;
  is_optional: boolean;
  checks?: { type: string; config: Record<string, unknown> }[];
}

export interface RubricDetail {
  id: string;
  slug: string;
  title: string;
  version: number;
  total_points: number;
  is_locked: boolean;
  voting_strategy: string;
  judge_mode: string;
  pass_mark: number;
  review_confidence_threshold: number;
  review_disagreement_threshold: number;
  fingerprint: string;
  criteria: RubricCriterion[];
}

export interface JudgeReliabilityRow {
  judge: string;
  model: string;
  criterion: string;
  samples: number;
  reliability: number;
  bias: number;
  tendency: "generous" | "harsh" | "calibrated";
  mean_absolute_error: number;
}

export interface LearnerPortfolio {
  learner: string;
  submissions: number;
  mean_percentage: number | null;
  trend: number;
  timeline: {
    date: string;
    assignment: string;
    percentage: number;
    run: string;
  }[];
  persistent_weaknesses: {
    key: string;
    summary: string;
    occurrences: number;
  }[];
}

export interface ConsolePreferences {
  workspace_title: string;
  accent: "indigo" | "teal" | "blue" | "plum";
  density: "comfortable" | "compact";
  dashboard_refresh_seconds: number;
  runs_per_page: number;
  show_dashboard_chart: boolean;
  show_dashboard_activity: boolean;
}

export interface Me {
  console?: ConsolePreferences;
  kind: "user" | "service_account";
  name: string;
  tenants: { slug: string; name: string; role: string }[];
  active_tenant: string | null;
  scopes: string[];
  permissions?: string[];
}

export const auth = {
  async signIn(username: string, password: string): Promise<Me> {
    const response = await fetch(`${AUTH_BASE}/token/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!response.ok) {
      throw new ApiError(
        "Those credentials were not accepted.",
        response.status,
      );
    }
    const { access } = (await response.json()) as { access: string };
    session.setTenant(null);
    session.setToken(access);
    return auth.adopt();
  },

  async useApiKey(key: string): Promise<Me> {
    session.setTenant(null);
    session.setToken(key.trim());
    return auth.adopt();
  },

  async adopt(): Promise<Me> {
    const me = await request<Me>("/me/");
    if (me.active_tenant) session.setTenant(me.active_tenant);
    return me;
  },

  async signUp(body: {
    email: string;
    password: string;
    organisation: string;
    slug?: string;
  }): Promise<{ tenant: { slug: string; name: string } }> {
    const result = await postJson<{
      tenant: { slug: string; name: string };
      tokens: { access: string };
    }>("/signup/", body);
    session.setToken(result.tokens.access);
    session.setTenant(result.tenant.slug);
    return result;
  },

  requestPasswordReset: (email: string) =>
    postJson<{ detail: string }>("/password/reset/", { email }),

  async confirmPasswordReset(body: {
    uid: string;
    token: string;
    password: string;
  }): Promise<void> {
    const result = await postJson<{ tokens: { access: string } }>(
      "/password/reset/confirm/",
      body,
    );
    session.setToken(result.tokens.access);
  },

  changePassword: async (current_password: string, password: string) => {
    const result = await postJson<{
      detail: string;
      tokens?: { access: string };
    }>("/password/change/", { current_password, password }, true);
    if (result.tokens?.access) {
      session.setToken(result.tokens.access);
    }
    return result;
  },

  signOut: () => session.clear(),
};

async function postJson<T>(
  path: string,
  body: unknown,
  withAuth = false,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (withAuth) {
    const token = session.token();
    if (token) headers.Authorization = `Bearer ${token}`;
    const tenant = session.tenant();
    if (tenant) headers["X-Tenant"] = tenant;
  }
  const response = await fetch(`${AUTH_BASE}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
  const text = await response.text();
  const parsed = text ? JSON.parse(text) : {};
  if (!response.ok) {
    throw new ApiError(
      typeof parsed.detail === "string" ? parsed.detail : "That did not work.",
      response.status,
      parsed,
    );
  }
  return parsed as T;
}

export const api = {
  overrideScore: (
    runId: string,
    criterion: string,
    points: number,
    reason: string,
  ) =>
    request<{ grade: Grade }>(`/runs/${runId}/override/`, {
      method: "POST",
      body: JSON.stringify({ criterion, points, reason }),
    }),

  releaseGrade: (runId: string, reason: string) =>
    request<{ released_at: string }>(`/runs/${runId}/release/`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  replayRun: (runId: string) =>
    request<{ run: Run; task_id: string }>(`/runs/${runId}/replay/`, {
      method: "POST",
    }),

  createConnection: (body: ConnectionWrite) =>
    request<Connection>("/connections/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateConnection: (id: string, body: Partial<ConnectionWrite>) =>
    request<Connection>(`/connections/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteConnection: (id: string) =>
    request<void>(`/connections/${id}/`, { method: "DELETE" }),

  testConnection: (id: string) =>
    request<{
      ok: boolean;
      stage: string;
      detail: string;
      available?: number;
      mapped?: number;
      unchanged?: number;
      unmapped?: number;
      unmapped_refs?: string[];
    }>(`/connections/${id}/test/`, { method: "POST" }),

  createGrader: (body: Partial<GraderProfile>) =>
    request<GraderProfile>("/graders/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateGrader: (id: string, body: Partial<GraderProfile>) =>
    request<GraderProfile>(`/graders/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteGrader: (id: string) =>
    request<void>(`/graders/${id}/`, { method: "DELETE" }),

  createTestSuite: (body: Partial<TestSuite>) =>
    request<TestSuite>("/test-suites/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateTestSuite: (id: string, body: Partial<TestSuite>) =>
    request<TestSuite>(`/test-suites/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteTestSuite: (id: string) =>
    request<void>(`/test-suites/${id}/`, { method: "DELETE" }),

  judge: (body: JudgeAsk) =>
    request<Judgement>("/judge/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  addMember: (body: { email: string; role: string }) =>
    request<Member>("/members/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  changeRole: (id: string, role: string) =>
    request<Member>(`/members/${id}/`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),

  removeMember: (id: string) =>
    request<void>(`/members/${id}/`, { method: "DELETE" }),

  issueKey: (body: {
    name: string;
    scopes: string[];
    expires_at?: string | null;
  }) =>
    request<{ key: ApiKeyRecord; secret: string; warning: string }>(
      "/api-keys/",
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),

  rotateKey: (id: string) =>
    request<{ key: ApiKeyRecord; secret: string; warning: string }>(
      `/api-keys/${id}/rotate/`,
      { method: "POST" },
    ),

  revokeKey: (id: string) =>
    request<ApiKeyRecord>(`/api-keys/${id}/`, { method: "DELETE" }),

  syncConnection: (id: string) =>
    request<{ task_id: string; connection: string }>(
      `/connections/${id}/sync/`,
      { method: "POST" },
    ),
};

export interface TestCaseSpec {
  id?: string;
  key: string;
  title: string;
  command: string;
  stdin: string;
  expectation: string;
  expected: string;
  expected_exit_code: number;
  timeout_s: number;
  points: number;
  is_blocking: boolean;
  hidden: boolean;
  is_active: boolean;
  order: number;
}

export interface TestSuite {
  id: string;
  assignment: string | null;
  rubric: string | null;
  slug: string;
  title: string;
  description: string;
  runtime: string;
  setup_command: string;
  working_directory: string;
  environment: Record<string, string>;
  timeout_s: number;
  criterion_key: string;
  weight: number;
  stop_on_failure: boolean;
  is_active: boolean;
  cases: TestCaseSpec[];
  case_count: number;
  total_points: number;
  created_at: string;
  updated_at: string;
}

export interface TestPlan {
  suite: string;
  runtime: string;
  setup: string;
  stops_on_failure: boolean;
  total_points: number;
  commands: {
    key: string;
    label: string;
    command: string;
    expectation: string;
    expected: string;
    timeout_s: number;
    points: number;
    blocking: boolean;
  }[];
  inactive_cases: string[];
}

export interface TestCatalogue {
  expectations: {
    name: string;
    label: string;
    detail: string;
    needs_expected: boolean;
  }[];
  runtimes: { name: string; label: string }[];
  limits: { suite_timeout_s: number; case_timeout_s: number };
}

export interface ToolSpec {
  name: string;
  title: string;
  summary: string;
  risk: "none" | "elevated" | "high";
  requires_sandbox: boolean;
  scope: string;
  parameters: Record<string, unknown>;
  granted_by: string[];
}

export interface JudgeDescription {
  native_media?: boolean;
  native_media_kinds?: string[];
  name: string;
  model: string;
  provider: string;
  deterministic: boolean;
  costs_money: boolean;
  supports_structured_output: boolean;
  available: boolean;
  reason: string;
}

export interface JudgeVerdict {
  judge: string;
  score: number;
  max_score: number;
  confidence: number;
  reasoning: string;
  strengths: string[];
  weaknesses: string[];
  citations: string[];
  tokens_used: number;
  cost_usd: number;
  from_cache: boolean;
}

export type OcrLanguage = "eng" | "fas" | "ara" | "eng+fas" | "eng+ara";

export interface Judgement {
  read?: {
    path: string;
    kind: string;
    language?: string;
    mime_type?: string;
    excerpt_bytes?: number;
    warnings?: string[];
    error?: string;
    media_mode?: string;
    ocr_language?: OcrLanguage;
    facts: number;
    included_facts?: number | null;
    excerpt_truncated?: boolean;
    unavailable: string[];
  }[];
  score: number;
  max_score: number;
  ratio: number;
  confidence: number;
  disagreement: number;
  strategy: string;
  blocked: boolean;
  panel: {
    used: string[];
    unavailable: string[];
    failed: string[];
    refused: string[];
  };
  verdicts: JudgeVerdict[];
  guardrails: { rule?: string; detail?: string; [key: string]: unknown }[];
  cost_usd: number;
  tokens_used: number;
}

export interface JudgeAsk {
  refresh?: boolean;
  media_mode?: "native" | "sampled";
  image_mode?: "native" | "ocr";
  ocr_language?: OcrLanguage;
  criterion: string;
  key?: string;
  title?: string;
  anchors?: { score: number; rationale: string }[];
  text?: string;
  content?: { path: string; content: string }[];
  files?: { path: string; content_base64: string }[];
  judges?: string[];
  max_score?: number;
  mode?: string;
  strategy?: string;
  guidance?: string;
  seed?: number;
}

export interface SandboxProfile {
  id: string;
  title: string;
  provider:
    "docker" | "vm" | "opensandbox" | "cubesandbox" | "kubernetes" | "custom";
  target: string;
  timeout_s: number;
  memory_mb: number;
  cpus: number;
  max_commands: number;
  is_active: boolean;
  configured: boolean;
  assigned_count: number;
}

export interface GraderProfile {
  id: string;
  slug: string;
  title: string;
  description: string;
  brief: string;
  skills: string[];
  sandbox_mode: "shared" | "isolated" | "read_only";
  sandbox_profile: string | null;
  sandbox_title: string | null;
  harness: "standard" | "focused";
  model_call_limit: number | null;
  tool_allowlist: string[] | null;
  triggers: string[];
  model: string;
  max_steps: number;
  is_active: boolean;
  tools: string[];
  risk: "none" | "elevated" | "high";
  created_at: string;
  updated_at: string;
}

export interface SkillDescription {
  name: string;
  label: string;
  detail: string;
  risk: "none" | "elevated" | "high";
  tools: string[];
  tool_specs?: ToolDescription[];
  requires: string[];
}

export interface GraderPreview {
  system_prompt: string;
  tools: string[];
  sandbox_mode: GraderProfile["sandbox_mode"];
  sandbox_profile: string | null;
  sandbox_title: string | null;
  harness: GraderProfile["harness"];
  model_call_limit: number | null;
  tool_allowlist: string[] | null;
  model: string;
  max_steps: number;
  risk: string;
  runs_when: string[] | string;
}

export interface Member {
  id: string;
  email: string;
  username: string;
  role: string;
  extra_permissions: string[];
  permissions: string[];
  created_at: string;
}

export interface ApiKeyRecord {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  last_used_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  is_active: boolean;
  created_at: string;
}

export interface RoleDescription {
  value: string;
  label: string;
  rank: number;
  permissions: string[];
  unrestricted: boolean;
}

export interface ConnectorDescription {
  name: string;
  title: string;
  version: string;
  is_source: boolean;
  is_sink: boolean;
  events: string[];
  required_config: string[];
  secret_config: string[];
  supports_webhook: boolean;
}

export interface ConnectionWrite {
  connector: string;
  label: string;
  is_active?: boolean;
  config?: Record<string, unknown>;
  credentials?: Record<string, string | null>;
  subscribed_events?: string[];
  assignment_map?: Record<string, string>;
}

export interface Connection {
  id: string;
  connector: string;
  label: string;
  is_active: boolean;
  config: Record<string, unknown>;
  credential_keys: string[];
  capabilities: {
    installed: boolean;
    title?: string;
    is_source?: boolean;
    is_sink?: boolean;
    supports_webhook?: boolean;
    events?: string[];
    required_config?: string[];
    secret_config?: string[];
    missing_config?: string[];
  };
  subscribed_events: string[];
  assignment_map: Record<string, string>;
  last_synced_at: string | null;
  last_error: string;
  webhook_path: string;
  health: {
    syncs_ok: number;
    syncs_failed: number;
    inbound_ok: number;
    inbound_failed: number;
    outbound_ok: number;
    outbound_failed: number;
    deliveries_accepted: number;
    deliveries_refused: number;
    window_hours: number;
  };
  created_at: string;
}

export type FlagCategory =
  "ai_authorship" | "plagiarism" | "manipulation" | "sandbox" | "other";

export type FlagState = "open" | "upheld" | "cleared" | "dismissed";

export interface ReviewFlagSignal {
  path?: string;
  score?: number;
  similarity?: number;
  detail?: string;
  matched_path?: string;
  matched_learner?: string;
  signals?: { detail: string; lines?: number[] }[];
}

export interface ReviewFlag {
  id: string;
  run: string;
  submission: string;
  learner: string;
  assignment: string;
  category: FlagCategory;
  key: string;
  state: FlagState;
  score: number;
  severity: Severity;
  summary: string;
  signals: ReviewFlagSignal[];
  locator: { path?: string; lines?: number[] };
  blocks_release: boolean;
  reviewer: string;
  reviewed_at: string | null;
  resolution_note: string;
  created_at: string;
}

export interface ReviewFlagSummary {
  open: number;
  blocking: number;
  by_category: Record<FlagCategory, number>;
  categories: { value: FlagCategory; label: string }[];
  states: { value: FlagState; label: string }[];
}

export const integrity = {
  resolveFlag: (id: string, state: FlagState, note: string) =>
    request<ReviewFlag>(`/review-flags/${id}/resolve/`, {
      method: "POST",
      body: JSON.stringify({ state, note }),
    }),
};

export type BoardVisibility = "private" | "link" | "participants";
export type BoardNaming = "display_name" | "handle" | "anonymous";
export type BoardRanking = "points" | "percentage" | "best_of" | "latest";

export interface Scoreboard {
  id: string;
  slug: string;
  title: string;
  description: string;
  assignments: string[];
  visibility: BoardVisibility;
  naming: BoardNaming;
  ranking: BoardRanking;
  released_only: boolean;
  include_held: boolean;
  hide_flagged: boolean;
  frozen_at: string | null;
  opens_at: string | null;
  closes_at: string | null;
  limit: number;
  refresh_seconds: number;
  is_active: boolean;
  share_token: string;
  share_url: string;
  entrants: number;
  created_at: string;
  updated_at: string;
}

export interface StandingRow {
  position: number;
  label: string;
  points: number;
  max_points: number;
  percentage: number;
  letter: string;
  attempts: number;
  at: string;
  is_you: boolean;
}

export interface BoardHeader {
  slug: string;
  title: string;
  description: string;
  ranking: BoardRanking;
  naming: BoardNaming;
  refresh_seconds: number;
  is_open: boolean;
  opens_at: string | null;
  closes_at: string | null;
  frozen_at: string | null;
}

export interface Standings {
  board: BoardHeader;
  entrants: number;
  generated_at: string;
  frozen: boolean;
  rows: StandingRow[];
}

export interface ParticipantLink {
  id: string;
  learner: string;
  learner_name: string;
  scoreboard: string | null;
  handle: string;
  token: string;
  url: string;
  expires_at: string | null;
  revoked_at: string | null;
  is_usable: boolean;
  views: number;
  last_seen_at: string | null;
  created_at: string;
}

export interface ParticipantDashboard {
  you: { name: string; handle: string };
  pending: number;
  attempts: {
    run_id: string;
    assignment: string;
    at: string;
    points: number;
    max_points: number;
    percentage: number;
    letter: string;
    passed: boolean;
    summary: string;
    feedback: {
      criterion: string;
      title: string;
      body: string;
      kind: string;
    }[];
  }[];
  skills: {
    criterion: string;
    samples: number;
    first: number;
    latest: number;
    best: number;
    mean: number;
    trend: number;
  }[];
  improving: string[];
  weakest: string[];
  standing: {
    board: BoardHeader;
    entrants: number;
    frozen: boolean;
    position: number | null;
    points: number | null;
    nearby: StandingRow[];
  } | null;
}

async function open_<T>(path: string): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(
      (body as { detail?: string }).detail ?? "That link did not work.",
      response.status,
      body,
    );
  }
  return body as T;
}

export const shared = {
  standings: (token: string) => open_<Standings>(`/boards/${token}/`),
  dashboard: (token: string) =>
    open_<ParticipantDashboard>(`/participants/${token}/`),
  myStandings: (token: string) =>
    open_<Standings>(`/participants/${token}/standings/`),
};

export const boards = {
  create: (body: Partial<Scoreboard>) =>
    request<Scoreboard>("/scoreboards/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  update: (id: string, body: Partial<Scoreboard>) =>
    request<Scoreboard>(`/scoreboards/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  remove: (id: string) =>
    request<void>(`/scoreboards/${id}/`, { method: "DELETE" }),

  rotate: (id: string) =>
    request<{ share_token: string; share_url: string }>(
      `/scoreboards/${id}/rotate/`,
      { method: "POST" },
    ),

  issueLink: (body: {
    learner: string;
    scoreboard?: string | null;
    handle?: string;
  }) =>
    request<ParticipantLink>("/participant-links/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  revokeLink: (id: string) =>
    request<ParticipantLink>(`/participant-links/${id}/revoke/`, {
      method: "POST",
    }),
};

export interface InspectorDescription {
  name: string;
  tool: string;
  title: string;
  description: string;
  sample: string;
  filename: string;
}

export interface SkillCatalogue {
  skills: SkillDescription[];
  built_in: Partial<GraderProfile>[];
  inspectors: InspectorDescription[];
}

export interface ToolDescription {
  name: string;
  title: string;
  summary: string;
  risk: SkillDescription["risk"];
  requires_sandbox: boolean;
  scope: string;
  parameters: { properties?: Record<string, unknown> };
  granted_by: string[];
}

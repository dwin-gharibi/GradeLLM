import { request } from "@/lib/api";

export interface Deployment {
  group: string;
  deployment: string;
  provider: string;
  model: string;
  strategy: string;
  credential_env: string;
  credential_present: boolean;
  healthy: boolean;
  in_cooldown: boolean;
  cooldown_remaining_s: number;
  quarantined: boolean;
  quarantine_reason: string;
  success_rate: number | null;
  p95_latency_s: number | null;
  samples: number;
  last_error: { class: string; message: string; at: string } | null;
  weight: number;
  rpm: number | null;
  tpm: number | null;
  context_window: number | null;
}

export interface GatewayHealth {
  generated_at: string;
  deployments: Deployment[];
}

export interface SpendSlice {
  cost_usd: string;
  calls: number;
  tokens: number;
}

export interface SpendSummary {
  window: string;
  window_start: string;
  window_end: string;
  total_usd: string;
  total_calls: number;
  total_tokens: number;
  by_key: (SpendSlice & {
    key_id: string | null;
    key_name: string;
    team: string;
  })[];
  by_model_group: (SpendSlice & { model_group: string })[];
  by_judge?: (SpendSlice & { judge: string })[];
}

export interface LedgerRow {
  id: string;
  created_at: string;
  key_name: string | null;
  run_id: string | null;
  judge: string;
  model_group: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: string;
  latency_ms: number;
  outcome: string;
  refusal_code?: string;
}

export interface VirtualKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  expires_at: string | null;
  revoked_at: string | null;
  disabled_at: string | null;
  is_enabled: boolean;
  max_budget_usd: string | null;
  budget_window: string;
  allowed_model_groups: string[];
  rpm_limit: number | null;
  tpm_limit: number | null;
  owner: string;
  team: string;
  purpose: string;
  metadata: Record<string, unknown>;
  spend: { cost_usd: string; calls: number; tokens: number } | null;
  created_at: string;
}

export interface Forecast {
  window: string;
  spent_usd: string;
  projected_usd: string | null;
  basis: string;
  confidence: "high" | "low";
}

export const gateway = {
  health: () => request<GatewayHealth>("/gateway/health/"),

  summary: (window: "day" | "week" | "month") =>
    request<SpendSummary>(`/spend/summary/?window=${window}`),

  ledger: (params: Record<string, string> = {}) =>
    request<{ count: number; results: LedgerRow[] }>(
      `/spend/ledger/?${new URLSearchParams(params)}`,
    ),

  forecast: (window: "day" | "week" | "month" = "day") =>
    request<Forecast>("/spend/forecast/?window=" + window),

  modelGroups: () =>
    request<{ model_groups: Record<string, string[]> }>("/spend/model-groups/"),

  keys: () => request<{ results: VirtualKey[] }>("/spend/keys/"),

  createKey: (payload: Partial<VirtualKey>) =>
    request<IssuedKey>("/spend/keys/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateKey: (id: string, payload: Partial<VirtualKey>) =>
    request<VirtualKey>(`/spend/keys/${id}/`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  rotateKey: (id: string) =>
    request<IssuedKey>(`/spend/keys/${id}/rotate/`, { method: "POST" }),

  deleteKey: (id: string) =>
    request<void>(`/spend/keys/${id}/`, { method: "DELETE" }),
};

export interface IssuedKey {
  key: VirtualKey;
  secret: string;
  warning: string;
}

export const BUDGET_WINDOWS = ["day", "week", "month", "total"] as const;

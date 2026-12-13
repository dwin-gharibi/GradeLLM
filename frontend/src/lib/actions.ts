import { request, type Run } from "@/lib/api";

export interface ActionOutcome {
  run: Run;
  detail?: string;
}

export interface Estimate {
  action: string;
  cost_usd: number;
  duration_s: number | null;
  confidence: "high" | "low";
  based_on: number;
  basis: string;
}

export interface BulkResult {
  results: Array<{
    run_id: string;
    ok: boolean;
    detail?: string;
    error?: string;
  }>;
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });

export const runActions = {
  requeue: (id: string, params: { bust_cache?: boolean; reason?: string }) =>
    post<ActionOutcome>(`/runs/${id}/requeue/`, params),

  rejudge: (
    id: string,
    params: {
      judges?: string[];
      criteria?: string[] | null;
      stance?: string | null;
      reason?: string;
    },
  ) => post<ActionOutcome>(`/runs/${id}/rejudge/`, params),

  cancel: (id: string, params: { reason?: string } = {}) =>
    post<ActionOutcome>(`/runs/${id}/cancel/`, params),

  release: (id: string, params: { reason: string }) =>
    post<ActionOutcome>(`/runs/${id}/release/`, params),

  hold: (id: string, params: { reason: string }) =>
    post<ActionOutcome>(`/runs/${id}/hold/`, params),

  override: (
    id: string,
    params: { criterion: string; points: number; reason: string },
  ) => post<ActionOutcome>(`/runs/${id}/override/`, params),

  estimate: (id: string, action: string, judges?: string[]) => {
    const query = new URLSearchParams({ action });
    if (judges?.length) query.set("judges", judges.join(","));
    return request<Estimate>(`/runs/${id}/estimate/?${query}`);
  },

  bulk: (
    action: string,
    runIds: string[],
    params: Record<string, unknown> = {},
  ) => post<BulkResult>("/runs/bulk/", { action, run_ids: runIds, params }),
};

export const ACTION_COPY: Record<
  string,
  { verb: string; past: string; reversible?: string }
> = {
  requeue: { verb: "Requeue", past: "Requeued" },
  rejudge: { verb: "Re-judge", past: "Re-judged" },
  cancel: { verb: "Cancel", past: "Cancelled" },
  release: { verb: "Release", past: "Released", reversible: "hold" },
  hold: {
    verb: "Hold for review",
    past: "Held for review",
    reversible: "release",
  },
  override: { verb: "Override", past: "Overridden" },
};

import { request } from "@/lib/api";

export type Layer = "deployment" | "tenant" | "assignment";

export interface FieldSchema {
  type: string;
  enum?: string[];
  choices?: string[];
  minimum?: number;
  maximum?: number;
  maxLength?: number;
  description?: string;
}
export interface ConfigurationSnapshot {
  fields: Record<string, FieldSchema>;
  assignment_overrides: Record<string, Record<string, unknown>>;
  inherited: Record<string, Record<string, unknown>>;
  resolved: Record<string, Record<string, unknown>>;
  overrides: Record<string, Record<string, unknown>>;
  sources: Record<string, Layer>;
  sections: string[];
  version: number | null;
  assignment: string | null;
  run_options: Record<string, unknown>;
  unavailable_modalities: Record<string, string>;
}

export interface ConfigIssue {
  path: string;
  message: string;
  severity?: "error" | "warning";
}

export interface ConfigReport {
  valid: boolean;
  errors: ConfigIssue[];
  warnings: ConfigIssue[];
  diff?: Array<{ path: string; before: unknown; after: unknown }>;
  payload?: Record<string, unknown>;
}

export interface ConfigVersion {
  version: number;
  created_at: string;
  actor: string;
  reason: string;
  is_active: boolean;
  restored_from: number | null;
  checksum: string;
  changes: number;
  summary: string;
}

export interface FeatureFlag {
  key: string;
  description: string;
  default_enabled: boolean;
  is_killed: boolean;
}

export interface ConfigSave {
  version?: number;
  assignment?: string;
  warnings?: ConfigIssue[];
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });

export const configuration = {
  get: () => request<ConfigurationSnapshot>("/configuration/config/"),

  validate: (config: Record<string, unknown>, assignment?: string) =>
    post<ConfigReport>("/configuration/config/validate/", {
      config,
      assignment,
    }),
  assignment: (slug: string, config: Record<string, unknown>, reason: string) =>
    request<ConfigSave>(
      `/configuration/config/assignments/${encodeURIComponent(slug)}/`,
      {
        method: "PUT",
        body: JSON.stringify({ config, reason }),
      },
    ),

  patch: (
    config: Record<string, unknown>,
    reason: string,
    unset: string[] = [],
  ) =>
    request<ConfigSave>("/configuration/config/", {
      method: "PATCH",
      body: JSON.stringify({ config, unset, reason }),
    }),

  history: (limit = 25) =>
    request<{ versions: ConfigVersion[] }>(
      `/configuration/config/history/?limit=${limit}`,
    ),

  version: (version: number) =>
    request<{ version: number; payload: Record<string, unknown> }>(
      `/configuration/config/versions/${version}/`,
    ),

  diff: (from: number, to: number) =>
    request<{ diff: Array<{ path: string; before: unknown; after: unknown }> }>(
      `/configuration/config/diff/?from=${from}&to=${to}`,
    ),

  rollback: (version: number, reason: string) =>
    post<ConfigSave>("/configuration/config/rollback/", { version, reason }),

  exportUrl: "/configuration/config/export/",

  import: (document: string, reason: string) =>
    post<ConfigSave>("/configuration/config/import/", {
      yaml: document,
      reason,
    }),

  flags: () =>
    request<{ enabled: Record<string, boolean>; flags: FeatureFlag[] }>(
      "/configuration/flags/",
    ),

  setFlag: (key: string, enabled: boolean, reason: string) =>
    request<{ key: string; enabled: boolean }>(`/configuration/flags/${key}/`, {
      method: "POST",
      body: JSON.stringify({ enabled, reason }),
    }),

  clearFlag: (key: string) =>
    request<{ key: string; enabled: boolean }>(`/configuration/flags/${key}/`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
};

export function flatten(
  value: Record<string, unknown>,
  prefix = "",
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (item && typeof item === "object" && !Array.isArray(item)) {
      Object.assign(out, flatten(item as Record<string, unknown>, path));
    } else {
      out[path] = item;
    }
  }
  return out;
}

export function nest(path: string, value: unknown): Record<string, unknown> {
  const parts = path.split(".");
  const root: Record<string, unknown> = {};
  let cursor = root;
  parts.forEach((part, index) => {
    if (index === parts.length - 1) cursor[part] = value;
    else cursor = (cursor[part] = {}) as Record<string, unknown>;
  });
  return root;
}

export function merge(
  into: Record<string, unknown>,
  from: Record<string, unknown>,
): Record<string, unknown> {
  const out = { ...into };
  for (const [key, value] of Object.entries(from)) {
    const existing = out[key];
    if (
      existing &&
      typeof existing === "object" &&
      !Array.isArray(existing) &&
      value &&
      typeof value === "object" &&
      !Array.isArray(value)
    ) {
      out[key] = merge(
        existing as Record<string, unknown>,
        value as Record<string, unknown>,
      );
    } else {
      out[key] = value;
    }
  }
  return out;
}

import { merge, nest, type FieldSchema } from "@/lib/configuration";

type Values = Record<string, unknown>;
type Edit = { kind: "set"; value: unknown } | { kind: "inherit" };
export type Draft = Record<string, Edit>;

export function updateDraft(
  draft: Draft,
  path: string,
  edit: Edit | null,
  resolved: Values,
  overrides: Values,
): Draft {
  const next = { ...draft };
  if (
    !edit ||
    (edit.kind === "inherit" && !Object.hasOwn(overrides, path)) ||
    (edit.kind === "set" &&
      JSON.stringify(edit.value) === JSON.stringify(resolved[path]))
  ) {
    delete next[path];
  } else {
    next[path] = edit;
  }
  return next;
}

export function draftValue(
  draft: Draft,
  path: string,
  resolved: Values,
  inherited: Values,
) {
  const edit = draft[path];
  if (!edit) return resolved[path];
  return edit.kind === "inherit" ? inherited[path] : edit.value;
}

function nested(values: Values) {
  let document: Values = {};
  for (const [path, value] of Object.entries(values)) {
    document = merge(document, nest(path, value));
  }
  return document;
}

export function payloads(draft: Draft, overrides: Values) {
  const patch: Values = {};
  const complete = { ...overrides };
  const unset: string[] = [];
  for (const [path, edit] of Object.entries(draft)) {
    if (edit.kind === "inherit") {
      unset.push(path);
      delete complete[path];
    } else {
      patch[path] = complete[path] = edit.value;
    }
  }
  return { patch: nested(patch), complete: nested(complete), unset };
}

export const optional = new Set([
  "grading.run_budget_usd",
  "quotas.daily_budget_usd",
  "notifications.quiet_hours_start",
  "notifications.quiet_hours_end",
  "retention.evidence_days",
  "retention.run_days",
  "retention.submission_days",
  "retention.audit_days",
  "policy.late.zero_after_days",
  "policy.resubmission.max_attempts",
]);

export function fieldProblem(
  path: string,
  value: unknown,
  schema?: FieldSchema,
) {
  if (schema?.type === "integer" || schema?.type === "number") {
    if (value == null && optional.has(path)) return;
    if (typeof value !== "number" || !Number.isFinite(value))
      return "Enter a number.";
    if (schema.type === "integer" && !Number.isInteger(value))
      return "Use a whole number.";
    if (schema.minimum != null && value < schema.minimum)
      return "Minimum " + schema.minimum + ".";
    if (schema.maximum != null && value > schema.maximum)
      return "Maximum " + schema.maximum + ".";
    if (path === "sandbox.cpus" && value <= 0)
      return "Use a value greater than zero.";
  }
  if (Array.isArray(value)) {
    if (path === "judges.panel" && !value.length)
      return "Choose at least one judge.";
    if (path === "agents.subagents" && value.length > 12)
      return "Choose up to 12 specialists.";
    if (value.includes("")) return "Remove empty lines.";
  }
}

export function matches(query: string, ...texts: (string | undefined)[]) {
  const words = (text: string) => text.toLowerCase().replace(/[_.-]+/g, " ");
  const target = words(texts.join(" "));
  return words(query)
    .trim()
    .split(/\s+/)
    .every((term) => target.includes(term));
}

export function readable(value: unknown): string {
  if (value == null || value === "") return "Not set";
  if (Array.isArray(value))
    return value.length ? value.join(", ") : "Empty list";
  if (typeof value === "boolean") return value ? "On" : "Off";
  return String(value);
}

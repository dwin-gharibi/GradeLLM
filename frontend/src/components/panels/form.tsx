"use client";

import clsx from "clsx";
import { useCallback, useId, useState, type ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { Notice, requestFailure } from "@/components/notice";

export interface DescribedError {
  message: string;
  fields: Array<{ field: string; messages: string[] }>;
  status: number | null;
}

export function describeApiError(error: unknown): DescribedError {
  const failure = requestFailure(error);
  if (!(error instanceof ApiError)) {
    return {
      message: failure.message,
      fields: [],
      status: null,
    };
  }

  const detail = error.detail;
  const fields: DescribedError["fields"] = [];
  let message = failure.message;

  const asMessages = (value: unknown): string[] => {
    if (typeof value === "string") return [value];
    if (Array.isArray(value)) return value.flatMap(asMessages);
    if (value && typeof value === "object") {
      return Object.entries(value as Record<string, unknown>).flatMap(
        ([key, child]) => asMessages(child).map((line) => `${key}: ${line}`),
      );
    }
    return [];
  };

  if (Array.isArray(detail)) {
    const lines = asMessages(detail);
    if (lines.length > 0) message = lines.join(" ");
  } else if (detail && typeof detail === "object") {
    const record = detail as Record<string, unknown>;
    for (const [field, value] of Object.entries(record)) {
      if (field === "detail") continue;
      const messages = asMessages(value);
      if (messages.length > 0) fields.push({ field, messages });
    }
    if (typeof record.detail === "string") message = record.detail;
    else if (fields.length > 0) message = "Check your entries";
  }

  return { message, fields, status: error.status };
}

export function FormErrors({
  error,
  title,
  children,
  action,
}: {
  error: unknown;
  title?: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  if (!error) return null;
  const described = describeApiError(error);
  const failure = requestFailure(error);
  const hasFields = described.fields.length > 0;
  const heading = title ?? (hasFields ? described.message : failure.title);

  return (
    <Notice tone="error" title={heading} icon={failure.icon} action={action}>
      {heading !== described.message && <p>{described.message}</p>}
      {hasFields && (
        <ul className="space-y-1">
          {described.fields.map(({ field, messages }) => (
            <li key={field} className="flex flex-wrap gap-x-2">
              {field !== "non_field_errors" && (
                <span className="font-medium text-ink">
                  {field
                    .replace(/_/g, " ")
                    .replace(/^./, (letter) => letter.toUpperCase())}
                </span>
              )}
              <span>{messages.join(" ")}</span>
            </li>
          ))}
        </ul>
      )}
      {children && <div className="mt-1">{children}</div>}
    </Notice>
  );
}

export function fieldErrors(error: unknown, field: string): string[] {
  if (!error) return [];
  return (
    describeApiError(error).fields.find((entry) => entry.field === field)
      ?.messages ?? []
  );
}

export function Field({
  label,
  hint,
  errors,
  children,
}: {
  label: string;
  hint?: ReactNode;
  errors?: string[];
  children: (props: {
    id: string;
    "aria-invalid": boolean | undefined;
    "aria-describedby": string | undefined;
  }) => ReactNode;
}) {
  const id = useId();
  const describedBy = hint || errors?.length ? `${id}-note` : undefined;

  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium leading-5">
        {label}
      </label>
      <div className="mt-1.5 min-w-0">
        {children({
          id,
          "aria-invalid": errors && errors.length > 0 ? true : undefined,
          "aria-describedby": describedBy,
        })}
      </div>
      {Boolean(hint || errors?.length) && (
        <p
          id={describedBy}
          className={clsx(
            "mt-1.5 text-xs leading-[1.5]",
            errors?.length ? "text-bad" : "text-ink-muted",
          )}
        >
          {errors?.length ? errors.join(" ") : hint}
        </p>
      )}
    </div>
  );
}

const CONTROL =
  "field-control block w-full rounded-md border bg-surface px-3 py-2 text-sm " +
  "text-ink transition-colors duration-150 placeholder:text-ink-faint " +
  "focus:outline-none " +
  "aria-[invalid=true]:border-bad aria-[invalid=true]:shadow-none";

export function TextInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input type="text" {...props} className={clsx(CONTROL, props.className)} />
  );
}

export function TextArea(
  props: React.TextareaHTMLAttributes<HTMLTextAreaElement>,
) {
  return <textarea {...props} className={clsx(CONTROL, props.className)} />;
}

export function SelectInput(
  props: React.SelectHTMLAttributes<HTMLSelectElement>,
) {
  return <select {...props} className={clsx(CONTROL, props.className)} />;
}

export function Toggle({
  label,
  checked,
  onChange,
  hint,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  hint?: string;
}) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 h-4 w-4 rounded accent-[rgb(var(--accent))]"
      />
      <span>
        {label}
        {hint && <span className="block text-xs text-ink-muted">{hint}</span>}
      </span>
    </label>
  );
}

export function Button({
  tone = "quiet",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: "primary" | "quiet" | "danger";
}) {
  return (
    <button
      type="button"
      {...props}
      className={clsx(
        "action-button inline-flex items-center justify-center gap-2 min-h-9 rounded-md border px-3 py-2 text-[13px] leading-5 " +
          "font-medium transition-colors duration-150 " +
          "disabled:cursor-not-allowed",
        tone === "primary" &&
          "border-transparent bg-accent text-white enabled:hover:brightness-110 enabled:active:brightness-95",
        tone === "quiet" &&
          "border-line bg-surface text-ink enabled:hover:border-line-strong enabled:hover:bg-surface-muted",
        tone === "danger" &&
          "border border-bad/40 bg-bad-soft text-bad hover:border-bad/70",
        props.className,
      )}
    />
  );
}

export function useWrite() {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [savedAt, setSavedAt] = useState<number | null>(null);

  const run = useCallback(
    async <T,>(action: () => Promise<T>): Promise<T | null> => {
      setSaving(true);
      setError(null);
      try {
        const result = await action();
        setSavedAt(Date.now());
        return result;
      } catch (caught) {
        setError(caught);
        return null;
      } finally {
        setSaving(false);
      }
    },
    [],
  );

  return { saving, error, savedAt, run, reset: () => setError(null) };
}

export function SaveRow({
  saving,
  savedAt,
  onSave,
  onCancel,
  onDelete,
  saveLabel = "Save",
  deleteLabel = "Delete",
  disabled,
}: {
  saving: boolean;
  savedAt: number | null;
  onSave: () => void;
  onCancel?: () => void;
  onDelete?: () => void;
  saveLabel?: string;
  deleteLabel?: string;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button tone="primary" onClick={onSave} disabled={saving || disabled}>
        {saving ? "Saving…" : saveLabel}
      </Button>
      {onCancel && (
        <Button onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
      )}
      {onDelete && (
        <Button
          tone="danger"
          onClick={onDelete}
          disabled={saving}
          className="ms-auto"
        >
          {deleteLabel}
        </Button>
      )}
      {savedAt !== null && !saving && (
        <span role="status" className="delta bg-ok-soft text-ok">
          Saved
        </span>
      )}
    </div>
  );
}

export function NotWritable({ children }: { children: ReactNode }) {
  return (
    <p className="well px-3 py-2 text-[12px] text-ink-muted">{children}</p>
  );
}

import clsx from "clsx";
import {
  CheckCircle2,
  CircleAlert,
  CircleDashed,
  CircleX,
  Clock3,
} from "lucide-react";
import type { ReactNode } from "react";

import type { EvidenceKind, Modality, Severity } from "@/lib/api";
import { Notice, requestFailure, RetryAction } from "./notice";

export function Card({
  title,
  subtitle,
  action,
  children,
  className,
  flush,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
}) {
  return (
    <section
      className={clsx("min-w-0", !flush && "panel animate-rise", className)}
    >
      {(title || action) && (
        <header
          className={clsx(
            "flex flex-wrap items-start justify-between gap-x-4 gap-y-2",
            flush ? "pb-4" : "panel-heading",
          )}
        >
          <div className="min-w-0">
            {title && (
              <h2 className="[overflow-wrap:anywhere] text-[17px] font-semibold tracking-tight text-ink">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="mt-1 max-w-prose text-[13px] leading-relaxed text-ink-muted">
                {subtitle}
              </p>
            )}
          </div>
          {action && <div className="max-w-full">{action}</div>}
        </header>
      )}
      <div className={clsx(!flush && "panel-content min-w-0")}>{children}</div>
    </section>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "neutral",
  size = "md",
  delta,
  deltaLabel,
  goodWhen = "up",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "neutral" | "ok" | "warn" | "bad";
  size?: "md" | "lg";
  delta?: number | null;
  deltaLabel?: string;
  goodWhen?: "up" | "down";
}) {
  const rising = (delta ?? 0) > 0;
  const flat = delta === undefined || delta === null || Math.abs(delta) < 0.005;
  const good = rising === (goodWhen === "up");

  return (
    <div className="panel panel-stat min-w-0 [overflow-wrap:anywhere]">
      <div className="flex items-start justify-between gap-2">
        <span className="label">{label}</span>
        {!flat && (
          <span
            className={clsx(
              "delta",
              good ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad",
            )}
            title={deltaLabel}
          >
            {rising ? "▲" : "▼"}
            {Math.abs(delta! * 100).toFixed(delta! < 0.1 ? 1 : 0)}%
          </span>
        )}
      </div>
      <div
        className={clsx(
          "figure mt-2 max-sm:text-[21px]",
          size === "lg" ? "text-[38px]" : "text-[26px]",
          tone === "ok" && "text-ok",
          tone === "warn" && "text-warn",
          tone === "bad" && "text-bad",
        )}
      >
        {value}
      </div>
      {hint && (
        <div className="mt-1.5 max-w-[30ch] text-[12px] leading-relaxed text-ink-muted">
          {hint}
        </div>
      )}
    </div>
  );
}

export function ConfidenceBar({
  value,
  threshold = 0.6,
  showLabel = true,
}: {
  value: number;
  threshold?: number;
  showLabel?: boolean;
}) {
  const pct = Math.min(100, Math.max(0, Math.round(value * 100)));
  const cutoff = Math.round(threshold * 100);
  const tone = value < threshold ? "bg-bad" : value < 0.8 ? "bg-warn" : "bg-ok";

  return (
    <div className="flex items-center gap-2.5">
      <div
        className="relative h-[7px] w-full overflow-hidden rounded-full bg-surface-sunken ring-1 ring-inset ring-line"
        role="meter"
        aria-valuenow={pct}
        aria-valuetext={`${pct}% confidence. Review below ${cutoff}%.`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Confidence"
      >
        <div
          className={clsx(
            "h-full rounded-full transition-[width] duration-500 ease-out",
            tone,
          )}
          style={{ width: `${pct}%` }}
        />
        <div
          aria-hidden
          className="absolute inset-y-0 w-px bg-ink/40"
          style={{ insetInlineStart: `${threshold * 100}%` }}
          title={`Escalates below ${Math.round(threshold * 100)}%`}
        />
      </div>
      {showLabel && (
        <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink-muted">
          {pct}%
        </span>
      )}
    </div>
  );
}

const MODALITY_LABELS: Record<Modality, { label: string; title: string }> = {
  execution: { label: "ran", title: "Observed by running the submission" },
  rule: { label: "rule", title: "Checked by a deterministic rule" },
  static: { label: "static", title: "Found by static analysis" },
  judge: { label: "judge", title: "An LLM judge's assessment" },
  vision: { label: "vision", title: "Assessed by a vision model" },
  external: { label: "external", title: "Produced by an external service" },
  human: { label: "human", title: "Entered by a person" },
  derived: { label: "derived", title: "Derived from other evidence" },
};

export function ModalityTag({ modality }: { modality: Modality }) {
  const meta = MODALITY_LABELS[modality] ?? {
    label: modality,
    title: modality,
  };
  const deterministic =
    modality === "execution" || modality === "rule" || modality === "static";

  return (
    <span
      title={meta.title}
      className={clsx(
        "inline-flex items-center rounded px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wide",
        deterministic
          ? "bg-surface-muted text-ink ring-1 ring-inset ring-line-strong"
          : "bg-surface-sunken text-ink-muted ring-1 ring-inset ring-line",
      )}
    >
      {meta.label}
    </span>
  );
}

const KIND_TONES: Record<EvidenceKind, string> = {
  violation: "bg-bad-soft text-bad",
  satisfaction: "bg-ok-soft text-ok",
  judgment: "bg-accent-soft text-accent",
  metric: "bg-surface-sunken text-ink-muted",
  observation: "bg-surface-sunken text-ink-muted",
  artifact: "bg-surface-sunken text-ink-muted",
  error: "bg-warn-soft text-warn",
  annotation: "bg-accent-soft text-accent",
};

export function KindBadge({ kind }: { kind: EvidenceKind }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-md px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wide",
        KIND_TONES[kind] ?? "bg-surface-sunken text-ink-muted",
      )}
    >
      {kind}
    </span>
  );
}

const SEVERITY_TONES: Record<Severity, string> = {
  critical: "border border-bad/50 bg-bad-soft text-bad",
  high: "bg-bad-soft text-bad",
  medium: "bg-warn-soft text-warn",
  low: "bg-surface-sunken text-ink-muted",
  info: "bg-surface-sunken text-ink-faint",
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  if (severity === "info") return null;
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-md px-2 py-1 text-[10.5px] font-semibold uppercase",
        SEVERITY_TONES[severity],
      )}
    >
      {severity}
    </span>
  );
}

export function StatusPill({ status }: { status: string }) {
  const failed = status === "failed" || status === "cancelled";
  const Icon =
    status === "completed"
      ? CheckCircle2
      : status === "needs_review"
        ? CircleAlert
        : failed
          ? CircleX
          : status === "pending"
            ? Clock3
            : CircleDashed;
  return (
    <span className="inline-flex max-w-full items-center gap-1.5 text-xs font-medium leading-5 text-ink-muted">
      <Icon
        aria-hidden
        size={15}
        strokeWidth={1.85}
        className={clsx(
          "shrink-0",
          status === "completed"
            ? "text-ok"
            : status === "needs_review"
              ? "text-warn"
              : failed
                ? "text-bad"
                : "text-ink-faint",
        )}
      />
      <span className="first-letter:uppercase">
        {status.replace(/_/g, " ")}
      </span>
    </span>
  );
}

export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden className={className}>
      <path fill="#0f977f" d="M3 23 49 3l1 23 12-5-14 38L19 47 3 59Z" />
      <path fill="#91f4c7" d="M3 23 49 3v23Z" />
      <path fill="#3bd39e" d="m3 23 46 3-30 21Z" />
      <path fill="#60e3b2" d="m19 47 30-21-1 33Z" />
      <path fill="#1bba8e" d="m3 23 16 24L3 59Z" />
      <path fill="#09816b" d="m19 47 10-11-26-13Z" />
    </svg>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 py-10 text-center">
      <span className="well grid h-10 w-10 place-items-center">
        <Mark className="h-5 w-5 opacity-40" />
      </span>
      <p className="max-w-[42ch] text-[13px] leading-relaxed text-ink-muted">
        {children}
      </p>
    </div>
  );
}

function LoaderMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden className={className}>
      <rect
        x="14"
        y="20"
        width="7"
        height="26"
        rx="1.5"
        className="fill-series-1"
      />
      <rect
        x="24"
        y="28"
        width="7"
        height="18"
        rx="1.5"
        className="fill-series-2"
      />
      <rect
        x="34"
        y="24"
        width="7"
        height="22"
        rx="1.5"
        className="fill-series-3"
      />
      <rect
        x="44"
        y="33"
        width="7"
        height="13"
        rx="1.5"
        className="fill-series-4"
      />
      <rect x="12" y="49" width="41" height="3" rx="1.5" className="fill-ink" />
    </svg>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div
      className="loading-state flex flex-col items-center gap-3 py-10"
      role="status"
    >
      <div className="relative grid h-14 w-14 place-items-center rounded-2xl border border-line bg-surface shadow-elevate">
        <LoaderMark className="grading-loader h-12 w-12" />
      </div>
      <p className="text-[13px] text-ink-faint">{label}…</p>
    </div>
  );
}

export function ErrorNote({
  error,
  title,
  onRetry,
  retrying,
}: {
  error: unknown;
  title?: string;
  onRetry?: () => void;
  retrying?: boolean;
}) {
  const failure = requestFailure(error);
  return (
    <Notice
      tone="error"
      title={title ?? failure.title}
      icon={failure.icon}
      action={onRetry && <RetryAction onRetry={onRetry} busy={retrying} />}
    >
      {failure.message}
    </Notice>
  );
}

export function formatPoints(points: number, max: number): string {
  return `${points.toFixed(1)} / ${max.toFixed(0)}`;
}

export function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const seconds = Math.round((Date.now() - then) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

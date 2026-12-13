"use client";

import clsx from "clsx";
import useSWR from "swr";

import { DataTable } from "@/components/charts";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher } from "@/lib/api";
import {
  formatDuration,
  summariseSteps,
  type StepRow,
  type StepStatus,
} from "@/lib/panels";

const STATUS_TONE: Record<StepStatus, string> = {
  succeeded: "bg-ok",
  cached: "bg-line-strong",
  running: "bg-accent",
  ready: "bg-line-strong",
  pending: "bg-line-strong",
  skipped: "bg-line-strong",
  failed: "bg-bad",
};

const STATUS_TEXT: Record<StepStatus, string> = {
  succeeded: "text-ok",
  cached: "text-ink-muted",
  running: "text-accent",
  ready: "text-ink-faint",
  pending: "text-ink-faint",
  skipped: "text-ink-faint",
  failed: "text-bad",
};

export function StepTrace({ steps }: { steps: StepRow[] }) {
  if (steps.length === 0) {
    return <Empty>This run has not scheduled any steps yet.</Empty>;
  }

  const times = steps
    .map((step) => step.started_at)
    .filter((value): value is string => Boolean(value))
    .map((value) => new Date(value).getTime());
  const ends = steps
    .map((step) => step.finished_at ?? step.started_at)
    .filter((value): value is string => Boolean(value))
    .map((value) => new Date(value).getTime());

  const first = times.length > 0 ? Math.min(...times) : 0;
  const last = ends.length > 0 ? Math.max(...ends) : first + 1;
  const span = Math.max(1, last - first);

  const cached = steps.filter(
    (step) => step.cache_hit || step.status === "cached",
  ).length;
  const failed = steps.filter((step) => step.status === "failed").length;

  return (
    <div>
      <p className="mb-3 text-sm text-ink-muted">
        {steps.length} steps across {formatDuration(span)}. {cached} served from
        cache
        {cached === steps.length && " - no worker executed on this run"}
        {failed > 0 && `, ${failed} failed`}.
      </p>

      <ol className="space-y-1">
        {steps.map((step) => {
          const startedAt = step.started_at
            ? new Date(step.started_at).getTime()
            : first;
          const finishedAt = step.finished_at
            ? new Date(step.finished_at).getTime()
            : startedAt;
          const offset = ((startedAt - first) / span) * 100;
          const width = Math.max(1.5, ((finishedAt - startedAt) / span) * 100);

          return (
            <li key={step.id} className="flex items-center gap-3 text-xs">
              <span
                className="w-56 shrink-0 truncate font-mono text-ink-muted"
                title={step.label}
              >
                {step.label}
              </span>
              <span className="relative h-3 flex-1 rounded-md bg-surface-sunken">
                <span
                  className={clsx(
                    "viz-mark absolute inset-y-0 rounded-md",
                    STATUS_TONE[step.status] ?? "bg-line-strong",
                  )}
                  style={{
                    insetInlineStart: `${Math.min(98.5, offset)}%`,
                    width: `${Math.min(width, 100 - Math.min(98.5, offset))}%`,
                  }}
                  title={`${step.status} · ${formatDuration(step.duration_ms)}`}
                />
              </span>
              <span
                className={clsx(
                  "w-16 shrink-0 text-end",
                  STATUS_TEXT[step.status],
                )}
              >
                {step.status}
              </span>
              <span className="w-16 shrink-0 text-end tabular-nums text-ink-faint">
                {formatDuration(step.duration_ms)}
              </span>
              {step.attempts > 1 && (
                <span className="shrink-0 rounded-md bg-warn-soft px-1.5 py-0.5 text-[10px] text-warn">
                  {step.attempts} tries
                </span>
              )}
            </li>
          );
        })}
      </ol>

      {steps.some((step) => step.error) && (
        <ul className="mt-4 space-y-1.5">
          {steps
            .filter((step) => step.error)
            .map((step) => (
              <li
                key={`error-${step.id}`}
                className="border-s-2 border-s-bad ps-3 text-xs text-bad"
              >
                <span className="font-mono">{step.label}</span> — {step.error}
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}

export function WorkerTable({ steps }: { steps: StepRow[] }) {
  const stats = summariseSteps(steps);
  if (stats.length === 0) return <Empty>No steps to summarise.</Empty>;

  return (
    <DataTable
      columns={[
        "Worker",
        "Steps",
        "Cached",
        "Retried",
        "Failed",
        "Mean",
        "Slowest",
        "Cost",
      ]}
      caption="Per-worker step figures"
      rows={stats.map((stat) => [
        stat.worker,
        stat.steps,
        `${Math.round((stat.cached / stat.steps) * 100)}%`,
        stat.retried,
        stat.failed,
        stat.steps > stat.cached ? formatDuration(stat.meanMs) : "—",
        formatDuration(stat.slowestMs),
        stat.costUsd > 0 ? `$${stat.costUsd.toFixed(4)}` : "$0",
      ])}
    />
  );
}

export function RunStepTracePanel({ runId }: { runId: string }) {
  const { data, error, isLoading } = useSWR<StepRow[]>(
    `/runs/${runId}/steps/`,
    fetcher,
  );

  return (
    <Card
      title="Step trace"
      subtitle="Where this run spent its wall clock, and what came out of cache"
    >
      {error ? (
        <ErrorNote error={error} />
      ) : isLoading || !data ? (
        <Loading />
      ) : (
        <StepTrace steps={data} />
      )}
    </Card>
  );
}

"use client";

import useSWR from "swr";

import { Legend, StackedBar, seriesColor } from "@/components/charts";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher } from "@/lib/api";
import type { RunManifest, RunPlan } from "@/lib/panels";

export function PlanSummary({ plan }: { plan: RunPlan }) {
  const workers = Object.entries(plan.by_worker).sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]),
  );
  const segments = workers.map(([worker, count], index) => ({
    key: worker,
    label: `${worker} ×${count}`,
    value: count,
    color: seriesColor(index),
  }));

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        {[
          ["Steps", String(plan.step_count)],
          ["Workers", String(workers.length)],
          [
            "Budgeted",
            plan.estimated_duration_s >= 60
              ? `${Math.round(plan.estimated_duration_s / 60)} min`
              : `${plan.estimated_duration_s}s`,
          ],
        ].map(([label, value]) => (
          <div key={label} className="rounded-md bg-surface-muted px-3 py-2">
            <div className="label">{label}</div>
            <div className="mt-0.5 text-sm">{value}</div>
          </div>
        ))}
      </div>

      {segments.length > 0 && (
        <div>
          <StackedBar segments={segments} height={22} showLabels={false} />
          <div className="mt-2">
            <Legend items={segments} />
          </div>
        </div>
      )}

      {plan.missing_workers.length > 0 && (
        <p role="alert" className="text-sm text-bad">
          {plan.missing_workers.join(", ")} — required by the rubric and not
          installed here, so those criteria will be scored on less evidence.
        </p>
      )}
      {plan.unavailable_workers.length > 0 && (
        <p role="alert" className="text-sm text-warn">
          {plan.unavailable_workers.join(", ")} — installed but not usable in
          this deployment.
        </p>
      )}
      {plan.notes.map((note) => (
        <p key={note} className="text-sm text-ink-muted">
          {note}
        </p>
      ))}
    </div>
  );
}

export function ManifestSummary({ manifest }: { manifest: RunManifest }) {
  const rubric = manifest.rubric;
  const workers = Object.entries(manifest.workers ?? {});
  const judges = Object.entries(manifest.judges ?? {});
  const options = Object.entries(manifest.options ?? {});

  if (!rubric && workers.length === 0 && judges.length === 0) {
    return <Empty>This run recorded no manifest.</Empty>;
  }

  return (
    <div className="space-y-4 text-sm">
      {rubric && (
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <span className="text-ink">
            {rubric.slug}
            <span className="text-ink-faint">@{rubric.version}</span>
          </span>
          <code
            className="font-mono text-[11px] text-ink-faint"
            title="Rubric fingerprint at the moment this run started"
          >
            {rubric.fingerprint?.slice(0, 16)}
          </code>
          {manifest.seed !== undefined && (
            <span className="text-xs text-ink-muted">seed {manifest.seed}</span>
          )}
        </div>
      )}

      {options.length > 0 && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted">
          {options.map(([key, value]) => (
            <li key={key}>
              <span className="text-ink-faint">{key}</span>{" "}
              <span className="font-mono">
                {Array.isArray(value) ? value.join(", ") : String(value)}
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <VersionList title="Workers pinned" entries={workers} />
        <VersionList title="Judges pinned" entries={judges} />
      </div>
    </div>
  );
}

function VersionList({
  title,
  entries,
}: {
  title: string;
  entries: [string, string][];
}) {
  if (entries.length === 0) return null;
  return (
    <div>
      <div className="label">{title}</div>
      <ul className="mt-1.5 space-y-0.5">
        {entries
          .slice()
          .sort((a, b) => a[0].localeCompare(b[0]))
          .map(([name, version]) => (
            <li
              key={name}
              className="flex justify-between gap-3 font-mono text-[11px] text-ink-muted"
            >
              <span className="truncate">{name}</span>
              <span className="shrink-0 text-ink-faint">{version}</span>
            </li>
          ))}
      </ul>
    </div>
  );
}

export function RunPlanPanel({ runId }: { runId: string }) {
  const { data, error, isLoading } = useSWR<RunPlan>(
    `/runs/${runId}/plan/`,
    fetcher,
  );

  return (
    <Card
      title="Execution plan"
      subtitle="What this rubric asks the pipeline to do, and whether this deployment can do it"
    >
      {error ? (
        <ErrorNote error={error} />
      ) : isLoading || !data ? (
        <Loading />
      ) : (
        <PlanSummary plan={data} />
      )}
    </Card>
  );
}

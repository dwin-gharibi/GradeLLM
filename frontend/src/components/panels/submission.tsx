"use client";

import clsx from "clsx";
import Link from "next/link";

import { modalityColor } from "@/components/charts";
import { activeRun } from "@/components/panels/inspector-runs";
import {
  ConfidenceBar,
  Empty,
  KindBadge,
  ModalityTag,
  SeverityBadge,
  StatusPill,
  formatPoints,
  relativeTime,
} from "@/components/primitives";
import type { Run, TimelineEntry } from "@/lib/api";
import {
  formatBytes,
  formatDuration,
  type AssetRow,
  type StepRow,
} from "@/lib/panels";

export function AssetList({
  assets,
  selected,
  onSelect,
}: {
  assets: AssetRow[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  if (assets.length === 0) return <Empty>This submission has no assets.</Empty>;

  return (
    <ul className="space-y-1" role="list">
      {assets.map((asset) => (
        <li key={asset.id}>
          <button
            type="button"
            onClick={() => onSelect(asset.id)}
            aria-current={asset.id === selected ? "true" : undefined}
            className={clsx(
              "flex w-full items-baseline justify-between gap-3 rounded-md px-2.5 py-2 text-start",
              asset.id === selected
                ? "bg-surface-sunken text-ink"
                : "text-ink-muted hover:bg-surface-muted",
            )}
          >
            <span className="min-w-0">
              <span className="block truncate font-mono text-xs text-ink">
                {asset.path}
              </span>
              <span className="text-[11px] text-ink-faint">
                {asset.language || asset.kind}
                {asset.detected?.is_rtl && " · rtl"}
              </span>
            </span>
            <span className="shrink-0 text-[11px] tabular-nums text-ink-faint">
              {formatBytes(asset.size_bytes)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function AssetDetail({
  asset,
  observations,
  steps,
  showEvidence = true,
  grading = false,
}: {
  asset: AssetRow;
  observations: TimelineEntry[];
  steps: StepRow[];
  showEvidence?: boolean;
  grading?: boolean;
}) {
  const detected = asset.detected ?? {};
  const facts: Array<[string, string]> = [
    ["Kind", asset.kind],
    ["Language", asset.language || detected.text_language || "undetected"],
    ["Media type", asset.mime_type || "unknown"],
    ["Size", formatBytes(asset.size_bytes)],
  ];
  if (detected.scripts?.length)
    facts.push(["Scripts", detected.scripts.join(", ")]);
  if (detected.frameworks?.length)
    facts.push(["Frameworks", detected.frameworks.join(", ")]);
  if (detected.detection_confidence !== undefined) {
    facts.push([
      "Detection",
      `${Math.round(detected.detection_confidence * 100)}% confident`,
    ]);
  }
  if (detected.is_rtl !== undefined) {
    facts.push([
      "Direction",
      detected.is_rtl ? "right to left" : "left to right",
    ]);
  }

  const mine = steps.filter(
    (step) => step.label === `${step.worker}:${asset.path}`,
  );

  return (
    <div className="space-y-5">
      <div>
        <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-xs text-ink-muted">{label}</dt>
              <dd className="mt-0.5 text-sm text-ink">{value}</dd>
            </div>
          ))}
        </dl>
        {asset.content_hash && (
          <details className="mt-4 text-xs text-ink-muted">
            <summary className="cursor-pointer py-1.5">
              SHA-256 checksum
            </summary>
            <code className="block select-all break-all font-mono">
              {asset.content_hash}
            </code>
          </details>
        )}
      </div>

      {mine.length > 0 && (
        <div>
          <div className="label">What each worker measured</div>
          <ul className="mt-1.5 space-y-2">
            {mine.map((step) => (
              <li key={step.id} className="text-xs">
                <div className="flex items-baseline gap-2">
                  <span className="font-mono text-ink">{step.worker}</span>
                  <span className="text-ink-faint">
                    {step.status} · {formatDuration(step.duration_ms)}
                  </span>
                </div>
                <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5">
                  {Object.entries(step.output ?? {}).map(([key, value]) => (
                    <li key={key} className="text-ink-muted">
                      <span className="text-ink-faint">{key}</span>{" "}
                      <span className="font-mono tabular-nums">
                        {typeof value === "object"
                          ? JSON.stringify(value).slice(0, 60)
                          : String(value)}
                      </span>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}

      {showEvidence && (
        <div>
          <div className="text-sm font-medium">
            {observations.length} observation
            {observations.length === 1 ? "" : "s"} about this file
          </div>
          {observations.length === 0 ? (
            <Empty>
              {grading
                ? "Evidence will appear here as grading progresses."
                : "No worker recorded anything about this file."}
            </Empty>
          ) : (
            <ul className="mt-1.5 divide-y divide-line">
              {observations.map((row) => (
                <li key={row.id} className="flex items-start gap-3 py-2">
                  <span
                    aria-hidden
                    className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                    style={{ background: modalityColor(row.modality) }}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <code className="font-mono text-[11px] text-ink">
                        {row.key}
                      </code>
                      <KindBadge kind={row.kind} />
                      <SeverityBadge severity={row.severity} />
                    </div>
                    <p className="mt-0.5 text-sm text-ink-muted">
                      {row.summary}
                    </p>
                  </div>
                  <ModalityTag modality={row.modality} />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function RunHistory({ runs, page = 1 }: { runs: Run[]; page?: number }) {
  if (runs.length === 0) {
    return <Empty>This submission has never been evaluated.</Empty>;
  }

  const ordered = [...runs].sort(
    (a, b) =>
      new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
  );
  const graded = ordered.filter(
    (run): run is Run & { grade: NonNullable<Run["grade"]> } =>
      !activeRun(run) && !!run.grade,
  );
  const compare = graded.length > 1 ? graded : ordered;
  const marks = graded.map((run) => run.grade.percentage);
  const disagrees =
    marks.length > 1 && Math.max(...marks) - Math.min(...marks) > 0.01;

  return (
    <div>
      {disagrees && (
        <p role="alert" className="mb-3 text-sm text-warn">
          These runs did not agree — {Math.min(...marks).toFixed(1)}% to{" "}
          {Math.max(...marks).toFixed(1)}%. Compare two of them to see what
          moved.
        </p>
      )}
      <div className="relative max-w-full overflow-x-auto">
        <table className="w-full min-w-[31rem] text-sm [&_td]:pe-3 [&_th]:pe-3">
          <caption className="sr-only">
            Evaluation runs for this submission
          </caption>
          <thead>
            <tr className="border-b border-line text-xs uppercase tracking-wide text-ink-faint">
              <th scope="col" className="pb-2 text-start font-medium">
                Run
              </th>
              <th scope="col" className="pb-2 text-start font-medium">
                Status
              </th>
              <th scope="col" className="pb-2 text-end font-medium">
                Score
              </th>
              <th scope="col" className="pb-2 text-start font-medium">
                Confidence
              </th>
              <th scope="col" className="pb-2 text-end font-medium">
                Took
              </th>
              <th scope="col" className="pb-2 text-end font-medium">
                When
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {ordered.map((run) => (
              <tr key={run.id}>
                <td className="py-2">
                  <Link
                    href={`/runs/${run.id}`}
                    className="font-mono text-xs text-accent hover:underline"
                  >
                    {run.id.slice(0, 8)}
                  </Link>
                </td>
                <td className="py-2">
                  <StatusPill status={run.status} />
                </td>
                <td className="py-2 text-end tabular-nums">
                  {run.grade && !activeRun(run)
                    ? formatPoints(run.grade.total_points, run.grade.max_points)
                    : "—"}
                </td>
                <td className="w-32 py-2">
                  {run.grade && !activeRun(run) ? (
                    <ConfidenceBar value={run.grade.confidence} />
                  ) : (
                    <span className="text-xs text-ink-faint">
                      {run.progress.done}/{run.progress.total}
                    </span>
                  )}
                </td>
                <td className="py-2 text-end tabular-nums text-xs text-ink-muted">
                  {run.duration_ms === null
                    ? "—"
                    : formatDuration(run.duration_ms)}
                </td>
                <td className="py-2 text-end text-xs text-ink-faint">
                  {relativeTime(run.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {compare.length > 1 && (
        <Link
          href={`/compare?left=${compare[1].id}&right=${compare[0].id}`}
          className="mt-3 inline-block text-xs text-accent hover:underline"
        >
          Compare the two most recent{" "}
          {graded.length > 1 ? "graded runs" : "runs"}
          {page > 1 && " on this page"}
        </Link>
      )}
    </div>
  );
}

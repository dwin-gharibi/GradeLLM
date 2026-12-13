import { ReferenceScores } from "./references";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Button, SelectInput } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { fetcher } from "@/lib/api";
import type { Version } from "@/lib/pipelines";

type Summary = {
  version: number;
  failures: number;
  reviews: number;
  cancelled: number;
  median_ms: number | null;
  p95_ms: number | null;
  cost_usd: number;
  tokens: number;
};
type Outcome = {
  run_id: string;
  status: string;
  percentage: number | null;
  passed: boolean | null;
};
export type Comparison = {
  baseline: Summary;
  candidate: Summary;
  matched: number;
  graded: number;
  truncated: boolean;
  mean_delta_pp: number | null;
  mean_absolute_delta_pp: number | null;
  pass_changes: number;
  pairs: {
    submission: string;
    baseline: Outcome;
    candidate: Outcome;
    delta_pp: number | null;
    pass_changed: boolean | null;
  }[];
};
function duration(ms: number | null) {
  if (ms === null) return "—";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}
function shift(value: number | null) {
  return value === null ? "—" : (value > 0 ? "+" : "") + value.toFixed(2);
}

export function CompareButton({ version }: { version: Version }) {
  const [open, setOpen] = useState(false);
  const [baseline, setBaseline] = useState(version.version - 1);
  const { data, error, isValidating, mutate } = useSWR<Comparison>(
    open ? `/pipelines/${version.id}/comparison/?baseline=${baseline}` : null,
    fetcher,
  );
  return (
    <>
      <Button onClick={() => setOpen(true)}>Compare versions</Button>
      <Dialog
        open={open}
        size="lg"
        onClose={() => setOpen(false)}
        title="Compare versions"
        description="Compare the most recent finished runs for the same submissions. This uses existing results."
      >
        <div className="space-y-4 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-ink-muted" htmlFor="baseline">
              Baseline
            </label>
            <SelectInput
              className="max-w-32"
              id="baseline"
              value={baseline}
              onChange={(e) => setBaseline(Number(e.target.value))}
            >
              {Array.from(
                { length: version.version - 1 },
                (_, index) => version.version - 1 - index,
              ).map((v) => (
                <option key={v} value={v}>
                  Version {v}
                </option>
              ))}
            </SelectInput>
            <span>Compared with version {version.version}</span>
            <Button
              disabled={isValidating}
              className="ml-auto"
              onClick={() => void mutate()}
            >
              Refresh
            </Button>
          </div>
          {error ? (
            <ErrorNote error={error} />
          ) : !data ? (
            <Loading />
          ) : data.matched ? (
            <Results
              data={data}
              pipeline={version.slug}
              key={version.id + ":" + baseline}
            />
          ) : (
            <div className="space-y-2 rounded-lg border border-dashed border-line-strong p-6 text-center">
              <h3 className="font-medium">No matching submissions yet</h3>
              <p className="text-ink-muted">
                Grade the same submission with v{baseline} and v
                {version.version}. Refresh this comparison when both runs
                finish.
              </p>
            </div>
          )}
        </div>
      </Dialog>
    </>
  );
}
function Results({ data, pipeline }: { data: Comparison; pipeline: string }) {
  const [showChanges, setShowChanges] = useState(false);
  const left = data.baseline,
    right = data.candidate;
  const rows = [
    ["Failed", left.failures, right.failures],
    ["Cancelled", left.cancelled, right.cancelled],
    ["Needs review", left.reviews, right.reviews],
    ["Median duration", duration(left.median_ms), duration(right.median_ms)],
    ["95th percentile", duration(left.p95_ms), duration(right.p95_ms)],
    [
      "Total tokens",
      left.tokens.toLocaleString(),
      right.tokens.toLocaleString(),
    ],
    [
      "Recorded cost",
      `$${left.cost_usd.toFixed(6)}`,
      `$${right.cost_usd.toFixed(6)}`,
    ],
  ];
  const filtered = showChanges
    ? data.pairs.filter((pair) => pair.pass_changed || pair.delta_pp === null)
    : data.pairs;
  return (
    <div className="space-y-4 tabular-nums">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          ["Graded pairs", `${data.graded} / ${data.matched}`],
          ["Mean change", shift(data.mean_delta_pp)],
          [
            "Mean absolute change",
            data.mean_absolute_delta_pp?.toFixed(2) ?? "—",
          ],
          ["Pass/fail changes", data.pass_changes],
        ].map(([name, value]) => (
          <div
            key={name}
            className="flex flex-col justify-between gap-1 rounded-lg border border-line bg-surface-sunken p-3"
          >
            <dt className="text-xs text-ink-muted">{name}</dt>
            <dd className="text-lg font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-ink-muted">
        {data.truncated
          ? "Showing the 100 most recent matched submissions. "
          : ""}
        Score changes are in percentage points for pairs with two grades. Timing
        and usage cover all matched runs, including cached results.
      </p>
      <ReferenceScores data={data} pipeline={pipeline} />
      <table className="w-full text-right text-xs">
        <caption className="sr-only">Run metrics by version</caption>
        <thead>
          <tr className="text-ink-muted">
            <th className="py-2 text-left">Metric</th>
            <th>v{left.version}</th>
            <th>v{right.version}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, a, b]) => (
            <tr className="border-t border-line" key={name}>
              <th scope="row" className="py-2 text-left font-normal">
                {name}
              </th>
              <td>{a}</td>
              <td>{b}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Matched submissions</h3>
        <label className="flex min-h-7 items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={showChanges}
            onChange={(e) => setShowChanges(e.target.checked)}
          />
          Only pass/fail changes or missing grades
        </label>
      </div>
      {filtered.length === 0 && (
        <p role="status" className="text-ink-muted">
          No pairs match this filter. Clear it to see all matched submissions.
        </p>
      )}
      <ul className="divide-y divide-line">
        {filtered.map((pair) => (
          <li
            key={pair.submission}
            className="grid grid-cols-2 items-center gap-2 py-3 sm:grid-cols-[1fr_1fr_1fr_auto]"
          >
            <span className="font-mono text-xs">
              {pair.submission.slice(0, 8)}
            </span>
            <span className="text-right font-medium sm:order-last">
              {pair.pass_changed && (
                <span className="mr-2 text-xs text-warn">
                  Pass/fail changed
                </span>
              )}
              {shift(pair.delta_pp)}
            </span>
            {[pair.baseline, pair.candidate].map((result, index) => (
              <Link
                key={result.run_id}
                className="rounded text-xs text-accent hover:underline"
                href={`/runs/${result.run_id}`}
                aria-label={`View run for ${pair.submission.slice(0, 8)}, version ${index ? right.version : left.version}, ${result.status}, ${result.percentage ?? "ungraded"}`}
              >
                v{index ? right.version : left.version} ·{" "}
                {result.percentage === null
                  ? result.status.replaceAll("_", " ")
                  : `${result.percentage.toFixed(1)}% · ${result.passed ? "Pass" : "Fail"}`}
                <span
                  aria-hidden
                  className="mt-1 block h-1.5 overflow-hidden rounded-full bg-surface-muted"
                >
                  <span
                    className={
                      index
                        ? "block h-full bg-series-3"
                        : "block h-full bg-series-1"
                    }
                    style={{
                      width:
                        Math.min(100, Math.max(0, result.percentage ?? 0)) +
                        "%",
                    }}
                  />
                </span>
              </Link>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

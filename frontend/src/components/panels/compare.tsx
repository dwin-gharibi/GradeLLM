"use client";

import clsx from "clsx";
import { ChevronDown, FileText, Search } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { CriterionScore, TimelineEntry } from "@/lib/api";
import {
  diffEvidence,
  signed,
  type CriterionDelta,
  type EvidenceDelta,
  type ManifestDelta,
} from "@/lib/panels";

export type Pair = { a: string; b: string };
const defaultNames = { a: "Run A", b: "Run B" };
const decimal = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
export function number(value: number) {
  return decimal.format(value);
}

export function changeText(delta: number) {
  return Math.abs(delta) < 0.005
    ? "0"
    : signed(
        delta,
        Math.abs(delta * 10 - Math.round(delta * 10)) < 0.001 ? 1 : 2,
      );
}

function readable(value: string) {
  const text = value.replace(/[._-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function percent(value: number | null) {
  return value == null ? "—" : number(value * 100) + "%";
}

export function SideMark({ side }: { side: "A" | "B" }) {
  return (
    <span
      aria-hidden
      className={clsx(
        "inline-flex size-5 shrink-0 items-center justify-center rounded text-xs font-semibold",
        side === "A"
          ? "bg-surface-muted text-ink-muted"
          : "bg-accent-soft text-accent",
      )}
    >
      {side}
    </span>
  );
}

const grid =
  "grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] items-center gap-x-2 gap-y-2 sm:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] sm:gap-x-4";

function ScoreRange({ a, b }: { a: number; b: number }) {
  if (![a, b].every((v) => v >= 0 && v <= 1)) return null;
  return (
    <span
      aria-hidden
      title={"A " + percent(a) + " · B " + percent(b)}
      className="relative mx-1 ms-auto h-4 w-[36%] shrink-0"
    >
      <span className="absolute inset-x-0 top-1/2 h-px bg-line-strong" />
      <span
        className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-ink-faint"
        style={{
          left: Math.min(a, b) * 100 + "%",
          width: Math.abs(b - a) * 100 + "%",
        }}
      />
      <span
        className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-ink-muted bg-surface"
        style={{ left: a * 100 + "%" }}
      />
      <span
        className="absolute top-1/2 size-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-current text-accent"
        style={{ left: b * 100 + "%" }}
      />
    </span>
  );
}

function ScoreCell({
  side,
  points,
  max,
}: {
  side: "A" | "B";
  points: number | null;
  max: number;
}) {
  return (
    <span className="flex items-baseline gap-1 text-sm tabular-nums sm:justify-end">
      <span className="text-xs text-ink-muted sm:hidden">{side}</span>
      {points == null ? (
        "—"
      ) : (
        <span>
          {number(points)}
          <span className="text-xs text-ink-muted"> / {number(max)}</span>
        </span>
      )}
    </span>
  );
}

function ScoreNotes({ score, name }: { score?: CriterionScore; name: string }) {
  if (!score)
    return (
      <p className="text-sm text-ink-muted">No score recorded for {name}.</p>
    );
  return (
    <div className="min-w-0 space-y-1 text-[13px] leading-relaxed">
      <p className="font-medium">{name}</p>
      <p className="text-ink-muted">
        {score.criterion_title} · {percent(score.confidence)} confidence
      </p>
      {!!score.penalty_applied && (
        <p>Penalty of {number(score.penalty_applied)} pts</p>
      )}
      {!!score.bonus_applied && (
        <p>Bonus of {number(score.bonus_applied)} pts</p>
      )}
      {score.breakdown?.blocked && <p>Blocked by a check</p>}
      {score.needs_review && (
        <p className="text-warn">{score.review_reason || "Review requested"}</p>
      )}
      {score.breakdown?.errors?.map((error, i) => (
        <p key={i} className="text-warn">
          {error}
        </p>
      ))}
    </div>
  );
}

export function CriterionDeltaTable({
  rows,
  names = defaultNames,
  left = [],
  right = [],
  correction,
}: {
  rows: CriterionDelta[];
  names?: Pair;
  left?: CriterionScore[];
  right?: CriterionScore[];
  correction?: (score: CriterionScore) => ReactNode;
}) {
  const [onlyChanged, setOnlyChanged] = useState(false);
  const a = new Map(left.map((item) => [item.criterion_key, item]));
  const b = new Map(right.map((item) => [item.criterion_key, item]));
  const entries = rows.map((row) => {
    const source = a.get(row.key);
    const target = b.get(row.key);
    const maxA = source?.max_points ?? row.maxPoints;
    const maxB = target?.max_points ?? row.maxPoints;
    const scaled = maxA !== maxB;
    const delta =
      row.leftPoints === null || row.rightPoints === null
        ? null
        : scaled
          ? maxA > 0 && maxB > 0
            ? (row.rightPoints / maxB - row.leftPoints / maxA) * 100
            : null
          : row.pointsDelta;
    const changed = delta === null || scaled || Math.abs(delta) >= 0.005;
    return { row, source, target, maxA, maxB, scaled, delta, changed };
  });
  if (!rows.length)
    return (
      <p className="py-4 text-sm text-ink-muted">
        No criterion scores are available for either run yet.
      </p>
    );

  const moved = entries.filter((item) => item.changed).length;
  const titles = new Set<string>();
  const repeatedTitles = new Set<string>();
  for (const { title } of rows) {
    if (titles.has(title)) repeatedTitles.add(title);
    titles.add(title);
  }
  const visible = onlyChanged
    ? entries.filter((item) => item.changed)
    : entries;
  return (
    <div className="min-w-0">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-[13px] text-ink-muted">
        <p>
          {moved === 0
            ? "Every criterion scored identically."
            : entries.some(({ scaled, delta }) => scaled || delta === null)
              ? moved +
                " of " +
                rows.length +
                " criteria differ in score, scale or availability."
              : moved + " of " + rows.length + " criteria moved."}
          {entries.some(({ scaled }) => scaled) &&
            " Different point scales are compared in percentage points (pp)."}
        </p>
        {((moved > 0 && moved < rows.length) || onlyChanged) && (
          <label className="flex min-h-7 items-center gap-2">
            <input
              type="checkbox"
              checked={onlyChanged}
              onChange={(e) => setOnlyChanged(e.target.checked)}
            />
            Changed scores only
          </label>
        )}
      </div>
      <div
        className={clsx(
          grid,
          "border-b border-line px-1 pb-2.5 text-xs font-medium text-ink-muted",
        )}
      >
        <span className="hidden sm:block">Criterion</span>
        {[names.a, names.b].map((name, index) => (
          <span
            key={index}
            className="flex min-w-0 items-center gap-1.5 sm:justify-end"
            title={name}
          >
            <SideMark side={index ? "B" : "A"} />
            <span className="truncate">{name}</span>
          </span>
        ))}
        <span className="text-end">Difference</span>
      </div>
      {visible.map(({ row, source, target, maxA, maxB, scaled, delta }) => (
        <details
          key={row.key}
          className="group/score border-b border-line last:border-0"
        >
          <summary
            className={clsx(
              grid,
              "cursor-pointer list-none px-1 py-4 hover:bg-surface-muted/50 [&::-webkit-details-marker]:hidden",
            )}
          >
            <span className="col-span-3 flex min-w-0 items-center gap-2.5 text-sm font-medium sm:col-span-1">
              <ChevronDown
                size={16}
                aria-hidden
                className="shrink-0 text-ink-muted transition-transform group-open/score:rotate-180"
              />
              <span className="min-w-0">
                {row.title}
                {repeatedTitles.has(row.title) && (
                  <code className="block text-xs font-normal text-ink-muted">
                    {row.key}
                  </code>
                )}
              </span>
              {row.leftPoints != null &&
                row.rightPoints != null &&
                maxA > 0 &&
                maxB > 0 && (
                  <ScoreRange
                    a={row.leftPoints / maxA}
                    b={row.rightPoints / maxB}
                  />
                )}
            </span>
            <ScoreCell side="A" points={row.leftPoints} max={maxA} />
            <ScoreCell side="B" points={row.rightPoints} max={maxB} />
            <span
              className={clsx(
                "text-end text-sm font-semibold tabular-nums",
                delta === null || Math.abs(delta) < 0.005
                  ? "text-ink-muted"
                  : delta < 0
                    ? "text-warn"
                    : "text-accent",
              )}
            >
              {delta == null ? (
                row.leftPoints === null ? (
                  "B only"
                ) : row.rightPoints === null ? (
                  "A only"
                ) : (
                  "No scale"
                )
              ) : (
                <>
                  <bdi dir="ltr">{changeText(delta)}</bdi>
                  <span className="text-xs font-normal">
                    {scaled ? " pp" : " pts"}
                  </span>
                </>
              )}
            </span>
          </summary>
          <div className="space-y-4 border-s-2 border-line-strong py-1 ps-4 pe-1 mb-5 sm:ms-2 sm:ps-6">
            {(source || target) && (
              <div className="grid gap-4 sm:grid-cols-2">
                <ScoreNotes score={source} name={"A · " + names.a} />
                <ScoreNotes score={target} name={"B · " + names.b} />
              </div>
            )}
            {row.modalities.length > 0 && (
              <div className="space-y-2.5 text-[13px]">
                <h4 className="font-medium">Evidence by source</h4>
                {row.modalities.map((item) => (
                  <div
                    key={item.modality}
                    className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 gap-y-1 tabular-nums sm:grid-cols-[minmax(0,1fr)_1fr_auto]"
                  >
                    <span className="font-medium text-ink-muted">
                      {readable(item.modality)}
                    </span>
                    <span>
                      A {percent(item.left)} · B {percent(item.right)}
                    </span>
                    <span className="col-span-2 text-xs text-ink-muted sm:col-span-1 sm:text-end">
                      {item.delta != null && (
                        <>
                          <bdi dir="ltr">{changeText(item.delta * 100)} pp</bdi>
                          {" · "}
                        </>
                      )}
                      {item.leftEvidence} vs {item.rightEvidence} observations
                    </span>
                  </div>
                ))}
              </div>
            )}
            {target && correction && (
              <div className="border-t border-line pt-3">
                <p className="mb-2 text-[13px] font-medium">
                  Correct B · {names.b}
                </p>
                {correction(target)}
              </div>
            )}
          </div>
        </details>
      ))}
    </div>
  );
}

export type Observation = EvidenceDelta & { criterion?: string | null };
export function compareObservations(
  a: TimelineEntry[],
  b: TimelineEntry[],
): Observation[] {
  const groups = new Map<string, [TimelineEntry[], TimelineEntry[]]>();
  for (const [side, rows] of [a, b].entries()) {
    for (const row of rows) {
      const key = JSON.stringify([
        row.key,
        row.asset,
        row.criterion,
        row.modality,
      ]);
      const group: [TimelineEntry[], TimelineEntry[]] = groups.get(key) ?? [
        [],
        [],
      ];
      group[side].push(row);
      groups.set(key, group);
    }
  }
  return Array.from(groups.values()).flatMap(([first, second]) =>
    Array.from({ length: Math.max(first.length, second.length) }, (_, i) => {
      const [row] = diffEvidence(first.slice(i, i + 1), second.slice(i, i + 1));
      return { ...row, criterion: (first[i] ?? second[i]).criterion };
    }),
  );
}

export function EvidenceDeltaList({
  rows,
  showUnchanged,
  names = defaultNames,
  criteria,
}: {
  rows: Observation[];
  showUnchanged: boolean;
  names?: Pair;
  criteria?: Map<string, string>;
}) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(6);
  const term = query.trim().toLowerCase();
  const visible = rows.filter(
    (row) =>
      (showUnchanged || row.change !== "same") &&
      (!term ||
        [
          row.key,
          row.asset,
          row.left?.summary,
          row.right?.summary,
          row.modality,
          row.criterion && (criteria?.get(row.criterion) ?? row.criterion),
        ].some((value) => value?.toLowerCase().includes(term))),
  );
  const labels = {
    only_left: "A only",
    only_right: "B only",
    changed: "changed",
    same: "unchanged",
  };
  return (
    <div className="min-w-0 [overflow-wrap:anywhere]">
      {(rows.length > 4 || query) && (
        <label className="mb-3 flex items-center gap-2 border-b border-line py-2.5 text-sm text-ink-muted">
          <Search size={16} aria-hidden className="shrink-0" />
          <input
            type="search"
            aria-label="Search observations"
            placeholder="Search observations, criteria or files"
            className="min-w-0 flex-1 bg-transparent"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(6);
            }}
          />
        </label>
      )}
      {!visible.length && (
        <p className="py-3 text-sm text-ink-muted">
          {!rows.length
            ? "No observations recorded."
            : term
              ? "No matching observations."
              : "All recorded observations match."}
        </p>
      )}
      <ul className="divide-y divide-line">
        {visible.slice(0, limit).map((row, index) => (
          <li key={index} className="space-y-3 py-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2 text-[13px]">
              <p className="font-medium" title={row.key}>
                {readable(row.key)}
                {row.criterion &&
                  " · " +
                    (criteria?.get(row.criterion) ?? readable(row.criterion))}
              </p>
              <span className="text-xs text-ink-muted">
                {readable(row.modality)} ·{" "}
                <span className="font-medium">{labels[row.change]}</span>
              </span>
            </div>
            {row.asset && (
              <p className="flex min-w-0 items-start gap-1.5 text-xs text-ink-muted">
                <FileText aria-hidden size={14} className="shrink-0" />
                <bdi dir="ltr" className="min-w-0">
                  {row.asset}
                </bdi>
              </p>
            )}
            <div className="grid gap-4 sm:grid-cols-2 sm:gap-7">
              {[row.left, row.right].map((side, i) => (
                <div key={i} className="min-w-0 space-y-1 text-sm">
                  <p className="text-xs font-medium text-ink-muted">
                    {i ? "B · " + names.b : "A · " + names.a}
                  </p>
                  <p className="whitespace-pre-wrap leading-relaxed">
                    {side ? side.summary || "No summary" : "Not recorded"}
                  </p>
                  {side && (
                    <p className="text-xs text-ink-muted">
                      {percent(side.confidence)} confidence
                      {side.severity !== "info" &&
                        " · " + readable(side.severity) + " severity"}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </li>
        ))}
      </ul>
      {visible.length > limit && (
        <button
          type="button"
          className="py-2 text-sm font-medium text-accent hover:underline"
          onClick={() => setLimit(limit + 12)}
        >
          Show more observations ({visible.length - limit} remaining)
        </button>
      )}
    </div>
  );
}

export function changedSettings(rows: ManifestDelta[]) {
  const groups = new Set<string>();
  for (const row of rows) {
    if (row.same) continue;
    const path = row.path;
    if (
      /(^|\.)(id|[a-z_]+_id|[a-z_]+_at|timestamp|grade_request_key|grade_request_hash|replay_of)$/.test(
        path,
      )
    )
      continue;
    if (/^rubric\.(slug|version|fingerprint)$/.test(path)) groups.add("Rubric");
    else if (/^judges\./.test(path)) groups.add("Registered judges");
    else if (/^workers\./.test(path)) groups.add("Registered workers");
    else if (/^(missing_workers|unavailable_workers)$/.test(path))
      groups.add("Worker availability");
    else if (
      /^options\.(judges|agentic_judges|worker_config\.judge\.|max_panel_size)/.test(
        path,
      )
    )
      groups.add("Judge settings");
    else if (/^options\.(workers|exclude_workers|worker_config\.)/.test(path))
      groups.add("Worker settings");
    else if (/^options\.test_suite_(ids|fingerprints)/.test(path))
      groups.add("Test selection");
    else if (/^options\.sandbox\./.test(path)) groups.add("Sandbox");
    else if (path === "seed" || path === "options.seed")
      groups.add("Random seed");
  }
  return [...groups];
}

export function ManifestDeltaTable({
  rows,
  names = defaultNames,
}: {
  rows: ManifestDelta[];
  names?: Pair;
}) {
  const differing = rows.filter((row) => !row.same);
  if (!rows.length)
    return (
      <p className="text-sm text-ink-muted">No run settings were recorded.</p>
    );
  if (!differing.length)
    return (
      <p className="text-sm text-ink-muted">
        Both runs recorded identical configuration values.
      </p>
    );
  return (
    <table className="w-full table-fixed text-xs [overflow-wrap:anywhere]">
      <caption className="sr-only">
        All recorded differences including run metadata
      </caption>
      <thead className="text-ink-muted">
        <tr>
          {["Recorded field", "A · " + names.a, "B · " + names.b].map(
            (label) => (
              <th
                key={label}
                scope="col"
                className="pb-3 pe-2 text-start font-medium"
              >
                {label}
              </th>
            ),
          )}
        </tr>
      </thead>
      <tbody className="divide-y divide-line font-mono">
        {differing.map((row) => (
          <tr key={row.path} className="align-top">
            {[row.path, row.left, row.right].map((value, i) => (
              <td key={i} dir="ltr" className="py-2 pe-2 text-start">
                {value ?? "—"}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import clsx from "clsx";
import {
  ArrowLeftRight,
  ArrowUpRight,
  ChevronDown,
  ClipboardList,
  FileSearch,
  History,
  ListFilter,
  Files,
  FileCheck2,
  ScanLine,
} from "lucide-react";
import { SceneHeader } from "@/components/extension-header";
import {
  activeRun,
  linkSelection,
  useInspectorRuns,
  useInspectorTimeline,
  type RunChoice,
} from "@/components/panels/inspector-runs";
import {
  changedSettings,
  changeText,
  compareObservations,
  CriterionDeltaTable,
  EvidenceDeltaList,
  ManifestDeltaTable,
  number,
  SideMark,
} from "@/components/panels/compare";
import { OverrideForm } from "@/components/panels/run-actions";
import { ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Me, type Run } from "@/lib/api";
import { diffCriteria, diffManifest, type RunManifest } from "@/lib/panels";

import styles from "./review.module.css";

interface RunDetail extends RunChoice {
  manifest?: RunManifest & {
    submission?: { assets?: { path: string; hash: string }[] };
  };
}

function identity(run: RunChoice) {
  return run.learner_name || run.assignment_title || "Run " + run.id.slice(-6);
}

function suggestedRun(runs: RunChoice[], other: string | null) {
  const selected = runs.find((run) => run.id === other);
  const choices = runs.filter((run) => run.id !== other);
  const graded = choices.filter((run) => run.grade);
  return (
    (
      (selected?.submission &&
        graded.find((run) => run.submission === selected.submission)) ||
      (selected?.rubric &&
        graded.find((run) => run.rubric === selected.rubric)) ||
      graded[0] ||
      choices[0]
    )?.id ?? null
  );
}

function dateLabel(run: RunChoice) {
  return new Date(run.created_at).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function selectedLabel(run: RunChoice) {
  return [
    run.learner_name,
    run.assignment_title,
    run.grade
      ? number(run.grade.percentage) + "%"
      : run.status?.replaceAll("_", " "),
    dateLabel(run),
    run.id.slice(-6),
  ]
    .filter(Boolean)
    .join(" · ");
}

function RunPicker({
  side,
  value,
  run,
  runs,
  other,
  onChange,
  failed,
}: {
  side: "A" | "B";
  value: string | null;
  run?: RunChoice;
  runs: RunChoice[];
  other: string | null;
  onChange: (next: string) => void;
  failed: boolean;
}) {
  const selected = failed
    ? undefined
    : (run ?? runs.find((item) => item.id === value));
  const grade = selected?.grade;
  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex items-center justify-between gap-2 text-xs text-ink-muted">
        <span className="flex items-center gap-2 font-medium">
          <SideMark side={side} /> {side === "A" ? "Baseline" : "Comparison"}
        </span>
        {value && (
          <Link
            aria-label={
              "Open run " +
              side +
              (selected ? " for " + identity(selected) : "")
            }
            href={"/runs/" + encodeURIComponent(value)}
            className="inline-flex items-center gap-1 py-1 hover:text-accent hover:underline"
          >
            Open run <ArrowUpRight size={13} aria-hidden />
          </Link>
        )}
      </div>
      <div className={styles.picker}>
        <div className="min-w-0">
          <div className="relative flex min-h-10 min-w-0 items-center justify-between gap-2 rounded-lg border border-line-strong bg-surface px-3 hover:border-accent focus-within:ring-2 focus-within:ring-accent">
            <span className="min-w-0 truncate text-base font-semibold tracking-tight">
              {failed
                ? "Run unavailable"
                : selected
                  ? identity(selected)
                  : value
                    ? "Loading run…"
                    : "Choose a run"}
            </span>
            <ChevronDown
              aria-hidden
              size={17}
              className="shrink-0 text-ink-muted"
            />
            <select
              aria-label={side === "A" ? "Baseline run A" : "Comparison run B"}
              value={value ?? ""}
              title={selected ? selectedLabel(selected) : "Choose a run"}
              onChange={(event) => onChange(event.target.value)}
              className="absolute inset-0 h-full w-full min-w-0 max-w-full cursor-pointer bg-surface text-sm text-ink opacity-0"
            >
              {!value && <option value="">Choose a run</option>}
              {value && !runs.some((item) => item.id === value) && (
                <option value={value}>
                  {failed
                    ? "Run unavailable"
                    : selected
                      ? selectedLabel(selected)
                      : "Linked run"}
                </option>
              )}
              {runs.map((item) => (
                <option
                  key={item.id}
                  disabled={item.id === other}
                  value={item.id}
                >
                  {selectedLabel(item)}
                </option>
              ))}
            </select>
          </div>
          {selected && (
            <div className="mt-2 space-y-1 text-xs text-ink-muted">
              {selected.learner_name && selected.assignment_title && (
                <p className="text-[13px]">{selected.assignment_title}</p>
              )}
              <div className="flex flex-wrap gap-x-2 gap-y-1">
                <time dateTime={selected.created_at}>
                  {dateLabel(selected)}
                </time>
                <span className="font-mono" title={selected.id}>
                  #{selected.id.slice(-6)}
                </span>
              </div>
            </div>
          )}
        </div>
        {grade ? (
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 tabular-nums">
            <strong className="text-2xl font-semibold tracking-tight">
              {number(grade.percentage)}%
            </strong>
            <span className="text-[13px] text-ink-muted">
              {number(grade.total_points)} / {number(grade.max_points)} pts
              {grade.letter && " · " + grade.letter}
            </span>
            {grade.needs_human_review && (
              <span className="text-xs font-medium text-warn">
                Needs review
              </span>
            )}
          </div>
        ) : (
          selected && (
            <p className="text-[13px] font-medium capitalize text-ink-muted">
              {selected.status?.replaceAll("_", " ") || "Ungraded"}
            </p>
          )
        )}
      </div>
    </div>
  );
}

const refreshInterval = (run?: Run) => (activeRun(run) ? 5000 : 0);

export default function ComparePage() {
  return (
    <Suspense fallback={<Loading />}>
      <CompareRuns />
    </Suspense>
  );
}

function CompareRuns() {
  const runs = useInspectorRuns();
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const params = useSearchParams();
  const left = params.get("left") || null;
  const right = params.get("right") || null;
  const options = runs.options;
  const rightId = right ?? suggestedRun(options, left);
  const leftId = left ?? suggestedRun(options, rightId);

  useEffect(() => {
    if ((leftId && !left) || (rightId && !right)) {
      linkSelection({ left: leftId ?? "", right: rightId ?? "" });
    }
  }, [left, right, leftId, rightId]);

  function choose(a: string | null, b: string | null) {
    linkSelection({ left: a ?? "", right: b ?? "" });
  }
  const a = useSWR<RunDetail>(
    leftId ? "/runs/" + encodeURIComponent(leftId) + "/" : null,
    fetcher,
    { refreshInterval },
  );
  const b = useSWR<RunDetail>(
    rightId ? "/runs/" + encodeURIComponent(rightId) + "/" : null,
    fetcher,
    { refreshInterval },
  );
  if (runs.error)
    return (
      <ErrorNote
        error={runs.error}
        onRetry={() => void runs.mutate()}
        retrying={runs.isValidating}
      />
    );
  if (runs.isLoading) return <Loading />;

  return (
    <div className={styles.workspace}>
      <SceneHeader scene="compare">
        <h1 className="text-2xl font-semibold tracking-tight">
          Compare two runs
        </h1>
        <p className="mt-1.5 text-sm leading-relaxed text-ink-muted">
          Choose a baseline and a second run. Open a criterion to see which
          evidence contributed to each score.
        </p>
        {runs.hasMore && (
          <button
            type="button"
            disabled={runs.isValidating}
            onClick={() => void runs.loadMore()}
            className="mt-2 inline-flex min-h-8 items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
          >
            <History size={14} aria-hidden />{" "}
            {runs.isValidating ? "Loading runs…" : "Load older runs"}
          </button>
        )}
      </SceneHeader>
      <div className="rounded-xl border border-line bg-surface">
        <section aria-label="Choose runs" className={styles.selection}>
          <RunPicker
            side="A"
            runs={options}
            value={leftId}
            other={rightId}
            run={a.data}
            failed={!!a.error}
            onChange={(id) => choose(id, rightId)}
          />
          <div className={styles.divider}>
            <button
              type="button"
              aria-label="Swap runs"
              title="Swap runs"
              disabled={!leftId || !rightId}
              className="inline-flex min-h-9 min-w-9 items-center justify-center gap-2 rounded-full border border-line px-2 text-xs font-medium text-ink-muted hover:bg-surface-muted hover:text-ink disabled:opacity-50"
              onClick={() => choose(rightId, leftId)}
            >
              <ArrowLeftRight size={17} aria-hidden className="rotate-90" />
              <span>Swap runs</span>
            </button>
          </div>
          <RunPicker
            side="B"
            runs={options}
            value={rightId}
            other={leftId}
            run={b.data}
            failed={!!b.error}
            onChange={(id) => choose(leftId, id)}
          />
        </section>
        {a.error || b.error ? (
          <ErrorNote
            title={
              a.error && b.error
                ? "Couldn’t load either run"
                : a.error
                  ? "Couldn’t load baseline run A"
                  : "Couldn’t load comparison run B"
            }
            error={a.error ?? b.error}
            onRetry={() => {
              if (a.error) void a.mutate();
              if (b.error) void b.mutate();
            }}
            retrying={a.isValidating || b.isValidating}
          />
        ) : !leftId || !rightId ? (
          <p className="border-t border-line p-5 text-sm text-ink-muted">
            You need two runs to compare results.{" "}
            <Link href="/runs" className="text-accent hover:underline">
              Open grading runs
            </Link>{" "}
            to find another result.
          </p>
        ) : leftId === rightId ? (
          <p className="border-t border-line p-5 text-sm">
            Choose two different runs to compare scores.
          </p>
        ) : !a.data || !b.data ? (
          <Loading label="Reading both runs" />
        ) : (
          <Comparison
            key={leftId + rightId}
            left={a.data}
            right={b.data}
            canCorrect={
              permissions.includes("*") || permissions.includes("run.override")
            }
            onRightChanged={() => void runs.mutate()}
          />
        )}
      </div>
    </div>
  );
}

function auditManifest(manifest?: RunDetail["manifest"]) {
  const assets = manifest?.submission?.assets;
  if (!assets) return manifest ?? {};
  return {
    ...manifest,
    submission: {
      ...manifest?.submission,
      assets: assets.map((asset) => JSON.stringify(asset)),
    },
  };
}

function Comparison({
  left,
  right,
  canCorrect,
  onRightChanged,
}: {
  left: RunDetail;
  right: RunDetail;
  canCorrect: boolean;
  onRightChanged: () => void;
}) {
  const [criterion, setCriterion] = useState("");
  const [showUnchanged, setShowUnchanged] = useState(false);
  const leftTimeline = useInspectorTimeline(left.id, left);
  const rightTimeline = useInspectorTimeline(right.id, right);
  const criteria = useMemo(
    () => diffCriteria(left.criterion_scores, right.criterion_scores),
    [left, right],
  );
  const titles = new Map(criteria.map((row) => [row.key, row.title]));
  const evidence = useMemo(
    () =>
      compareObservations(leftTimeline.data ?? [], rightTimeline.data ?? []),
    [leftTimeline.data, rightTimeline.data],
  );
  const manifest = useMemo(
    () =>
      diffManifest(auditManifest(left.manifest), auditManifest(right.manifest)),
    [left, right],
  );
  const differentScale = left.grade?.max_points !== right.grade?.max_points;
  const difference =
    left.grade && right.grade
      ? differentScale
        ? right.grade.percentage - left.grade.percentage
        : right.grade.total_points - left.grade.total_points
      : null;
  const criterionKeys = [
    ...new Set(
      evidence
        .map((row) => row.criterion)
        .filter((key): key is string => !!key),
    ),
  ];
  const selected = criterionKeys.includes(criterion) ? criterion : "";
  const filtered = selected
    ? evidence.filter((row) => row.criterion === selected)
    : evidence;
  const differing = filtered.filter((row) => row.change !== "same").length;
  const timelineError = leftTimeline.error ?? rightTimeline.error;
  const ready = !!leftTimeline.data && !!rightTimeline.data && !timelineError;
  const names = { a: identity(left), b: identity(right) };
  const settings = changedSettings(manifest);
  const complete =
    !!left.manifest?.rubric?.fingerprint &&
    !!right.manifest?.rubric?.fingerprint;
  const identified = !!left.submission && !!right.submission;
  const sameSubmission =
    left.submission && left.submission === right.submission;
  const rubric = (run: RunDetail) => {
    const info = run.manifest?.rubric;
    return info?.slug
      ? info.slug.replaceAll("-", " ").replaceAll("_", " ") +
          " v" +
          info.version
      : null;
  };
  const first = rubric(left),
    second = rubric(right);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 border-y border-line bg-surface-muted/60 px-4 py-3 sm:px-5">
        <p className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1 text-sm font-medium">
          {difference === null ? (
            "Both runs need a grade to compare totals"
          ) : Math.abs(difference) < 0.005 ? (
            "Same overall score"
          ) : (
            <>
              <strong
                className={clsx(
                  "text-xl font-semibold tabular-nums",
                  difference < 0 ? "text-warn" : "text-accent",
                )}
              >
                <bdi dir="ltr">{changeText(difference)}</bdi>{" "}
                {differentScale ? "percentage points" : "pts"}
              </strong>
              <span>
                {names.a === names.b
                  ? "B compared with A"
                  : names.b + " compared with " + names.a}
              </span>
            </>
          )}
        </p>
        {identified && (
          <span className="inline-flex items-center gap-1.5 text-[13px] text-ink-muted">
            {sameSubmission ? (
              <FileCheck2 size={15} aria-hidden />
            ) : (
              <Files size={15} aria-hidden />
            )}
            {sameSubmission ? "Same submission" : "Different submissions"}
            {differentScale &&
              difference !== null &&
              " · Different point scales"}
          </span>
        )}
      </div>
      <nav
        aria-label="Comparison sections"
        className="flex flex-wrap items-center gap-x-5 border-b border-line px-4 text-[13px] font-medium text-ink-muted sm:px-5"
      >
        <a
          href="#scores"
          className="inline-flex items-center gap-1.5 py-3 hover:text-accent"
        >
          <ClipboardList size={15} aria-hidden /> Scores ({criteria.length})
        </a>
        <a
          href="#observations"
          className="inline-flex items-center gap-1.5 py-3 hover:text-accent"
        >
          <FileSearch size={15} aria-hidden /> Observations
          {ready && " (" + evidence.length + ")"}
        </a>
        <a
          href="#setup"
          className="inline-flex items-center gap-1.5 py-3 hover:text-accent"
        >
          <ScanLine size={15} aria-hidden /> Grading setup
        </a>
      </nav>
      <section id="scores" className="space-y-2 px-4 py-4 sm:px-5">
        <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          Criterion scores
        </h2>
        {first && second && (
          <p className="text-[13px] text-ink-muted">
            {first === second
              ? "Both runs use " + first
              : "A uses " + first + ". B uses " + second}
            .
          </p>
        )}
        <CriterionDeltaTable
          rows={criteria}
          names={names}
          left={left.criterion_scores}
          right={right.criterion_scores}
          correction={
            canCorrect && right.grade
              ? (score) => (
                  <OverrideForm
                    runId={right.id}
                    score={score}
                    released={!!right.grade?.released_at}
                    onChanged={onRightChanged}
                  />
                )
              : undefined
          }
        />
      </section>
      <section
        id="observations"
        className="border-t border-line px-4 py-4 sm:px-5"
      >
        <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            Observations
          </h2>
          {ready && evidence.length > 0 && (
            <div className="flex min-w-0 flex-wrap items-center gap-3">
              {criterionKeys.length > 0 && (
                <label className="flex min-w-0 max-w-full items-center gap-1.5 text-ink-muted">
                  <ListFilter size={15} aria-hidden className="shrink-0" />
                  <select
                    className="h-9 min-w-0 max-w-56 rounded-md border border-line bg-surface px-2 text-[13px] text-ink"
                    value={selected}
                    aria-label="Filter observations by criterion"
                    onChange={(event) => setCriterion(event.target.value)}
                  >
                    <option value="">All criteria</option>
                    {criterionKeys.map((key) => (
                      <option key={key} value={key}>
                        {titles.get(key) || key}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="flex items-center gap-2 text-[13px] text-ink-muted">
                <input
                  type="checkbox"
                  checked={showUnchanged}
                  onChange={(event) => setShowUnchanged(event.target.checked)}
                />
                Show unchanged
              </label>
            </div>
          )}
        </div>
        {timelineError ? (
          <ErrorNote
            title={
              leftTimeline.error && rightTimeline.error
                ? "Couldn’t load either timeline"
                : leftTimeline.error
                  ? "Couldn’t load the timeline for run A"
                  : "Couldn’t load the timeline for run B"
            }
            error={timelineError}
            onRetry={() => {
              if (leftTimeline.error) void leftTimeline.mutate();
              if (rightTimeline.error) void rightTimeline.mutate();
            }}
            retrying={leftTimeline.isValidating || rightTimeline.isValidating}
          />
        ) : !ready ? (
          <Loading label="Reading both timelines" />
        ) : (
          <>
            {!!evidence.length && (
              <p className="mb-2 text-[13px] text-ink-muted">
                {differing} {differing === 1 ? "difference" : "differences"}{" "}
                across {filtered.length}{" "}
                {filtered.length === 1 ? "observation" : "observations"}
              </p>
            )}
            <EvidenceDeltaList
              rows={filtered}
              showUnchanged={showUnchanged}
              names={names}
              criteria={titles}
            />
          </>
        )}
      </section>
      <section
        id="setup"
        className="space-y-2 border-t border-line px-4 py-4 sm:px-5"
      >
        <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          Grading setup
        </h2>
        <p className="text-sm leading-relaxed text-ink-muted">
          {!complete
            ? "A rubric record is missing, so some grading settings may be unavailable."
            : settings.length
              ? "Recorded differences include " +
                settings.map((label) => label.toLowerCase()).join(", ") +
                "."
              : "The recorded rubric, judges, workers and selected tests match."}
        </p>
        <details className="group/audit">
          <summary className="flex cursor-pointer list-none items-center gap-2 py-2 text-[13px] font-medium text-accent [&::-webkit-details-marker]:hidden">
            <ChevronDown
              size={16}
              aria-hidden
              className="transition-transform group-open/audit:rotate-180"
            />{" "}
            Technical audit
          </summary>
          <p className="mb-4 mt-1 text-[13px] leading-relaxed text-ink-muted">
            File hashes, IDs and timestamps can differ even when the grading
            settings match.
          </p>
          <ManifestDeltaTable rows={manifest} names={names} />
        </details>
      </section>
    </>
  );
}

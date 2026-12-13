"use client";

import { useState } from "react";
import { Sketch, type Scene } from "./grading-scene";
import { SceneExplorer } from "./scene-explorer";
import { BrandIcon } from "./brand-icon";
import type { CriterionScore, Run, JudgeArena } from "@/lib/api";

export type RunView =
  | "breakdown"
  | "tests"
  | "agents"
  | "desktop"
  | "evidence"
  | "judges"
  | "feedback";
const stops: [RunView, string, Scene][] = [
  ["tests", "Tests", "checklist"],
  ["agents", "Agents", "team"],
  ["desktop", "Desktop", "input"],
  ["evidence", "Evidence timeline", "trace"],
  ["judges", "Judge arena", "judge"],
  ["breakdown", "Breakdown", "metrics"],
  ["feedback", "Feedback", "review"],
];

export function RunFlow({
  tab,
  change,
  run,
  desktop,
}: {
  tab: RunView;
  change: (v: RunView) => void;
  run: Run;
  desktop: boolean;
}) {
  const criteria = run.criterion_scores ?? [];
  const grade = run.grade;
  const judged = criteria.filter((c) =>
    c.breakdown?.modalities?.some(
      (m) => m.modality === "judge" && m.evidence_count > 0,
    ),
  );
  const held = criteria.filter((c) => c.needs_review);
  const summary: Record<RunView, string> = {
    tests: "Inspect the recorded test outcomes, commands and points.",
    agents: "Follow the steps and tool calls recorded by grading agents.",
    desktop:
      "Inspect the submission in an interactive sandbox when a runner is available.",
    evidence: "Trace findings to the steps that produced them.",
    judges: judged.length
      ? judged.length +
        (judged.length === 1 ? " criterion includes" : " criteria include") +
        " a judge contribution. Compare scores and inspect the reasoning."
      : "Compare any individual judgments recorded for this run.",
    breakdown: grade
      ? criteria.length +
        (criteria.length === 1
          ? " scoring criterion · "
          : " scoring criteria · ") +
        (held.length
          ? held.length + " marked for review"
          : grade.released_at
            ? "Grade released"
            : grade.needs_human_review
              ? "Awaiting review"
              : "Grade not released")
      : run.progress.done + " of " + run.progress.total + " steps completed.",
    feedback: grade?.released_at
      ? "This grade has been released."
      : "Read the feedback before releasing the grade.",
  };
  return (
    <SceneExplorer
      title="Explore this run"
      label="Run detail"
      current={tab}
      onSelect={change}
      items={stops
        .filter(([id]) => id !== "desktop" || desktop)
        .map(([id, label, scene]) => ({
          id,
          label,
          scene,
          description: summary[id],
        }))}
    />
  );
}

export function Gauge({ value, label }: { value: number; label: string }) {
  const percent = Math.max(0, Math.min(value, 1)) * 100;
  return (
    <div className="gauge">
      <svg viewBox="0 0 100 100" aria-hidden="true" fill="none" strokeWidth={8}>
        <circle cx="50" cy="50" r="43" stroke="rgb(var(--line))" />
        <circle
          className="gauge-arc"
          cx="50"
          cy="50"
          r="43"
          transform="rotate(-90 50 50)"
          stroke="rgb(var(--accent-ink))"
          strokeLinecap="round"
          pathLength="100"
          strokeDasharray="100"
          strokeDashoffset={100 - percent}
        />
      </svg>
      <strong>{label}</strong>
    </div>
  );
}

export function ScoreInspector({ scores }: { scores: CriterionScore[] }) {
  const [key, choose] = useState("");
  const selected =
    scores.find((c) => c.criterion_key === key) ??
    scores.find((c) => c.needs_review) ??
    scores[0];
  if (!selected) return null;
  const readings = selected.breakdown?.modalities ?? [];
  return (
    <section className="panel score-inspector">
      <div className="min-w-0">
        <h2 className="mb-2 text-base font-semibold tracking-tight">
          Points by criterion
        </h2>
        <div
          className="max-h-60 overflow-auto"
          role="group"
          aria-label="Choose a criterion"
        >
          {scores.map((row) => (
            <button
              key={row.criterion_key}
              type="button"
              onClick={() => choose(row.criterion_key)}
              aria-pressed={row === selected}
              className="criterion-select"
            >
              <span className="flex justify-between gap-2">
                <span className="text-start">
                  {row.criterion_title || row.criterion_key}
                </span>
                <b className="shrink-0 tabular-nums">
                  {+row.points.toFixed(2)} / {row.max_points}
                </b>
              </span>
              <span
                aria-hidden
                className="block h-1.5 overflow-hidden rounded bg-line"
              >
                <span
                  className="block h-full rounded bg-accent"
                  style={{
                    width: Math.max(0, Math.min(row.ratio, 1)) * 100 + "%",
                  }}
                />
              </span>
            </button>
          ))}
        </div>
      </div>
      <div
        className="flex min-w-0 flex-wrap items-center gap-5"
        aria-live="polite"
      >
        <Gauge
          value={selected.ratio}
          label={Math.round(selected.ratio * 100) + "%"}
        />
        <div className="min-w-[140px] flex-1 text-[13px]">
          <h3 className="text-base font-semibold tracking-tight">
            {selected.criterion_title || selected.criterion_key}
          </h3>
          <p className="mb-2 text-ink-muted">
            {Math.round(selected.confidence * 100)}% confidence
          </p>
          {selected.needs_review && (
            <p className="mb-2 text-warn">
              {selected.review_reason || "Review requested"}
            </p>
          )}
          {readings.length ? (
            <ul className="space-y-1">
              {readings.map((m) => (
                <li
                  key={m.modality}
                  className="flex items-center justify-between gap-2"
                >
                  <span className="capitalize">
                    {m.modality} · {m.evidence_count}{" "}
                    {m.evidence_count === 1 ? "observation" : "observations"}
                  </span>
                  <b>{Math.round(m.ratio * 100)}%</b>
                </li>
              ))}
            </ul>
          ) : (
            <p>No source readings recorded.</p>
          )}
          <a
            className="mt-3 inline-block font-medium text-accent hover:underline"
            href={"#points-" + selected.criterion_key}
          >
            Inspect calculation
          </a>
        </div>
      </div>
    </section>
  );
}

export function JudgeChart({
  scores,
  select,
  selection,
}: {
  scores: Record<string, number>;
  select: (judge: string) => void;
  selection: string;
}) {
  const values = Object.entries(scores);
  if (!values.length) return null;
  return (
    <div role="group" aria-label="Judge scores" className="space-y-1">
      {values.map(([judge, ratio]) => (
        <button
          key={judge}
          type="button"
          aria-pressed={judge === selection}
          onClick={() => select(judge)}
          className="judge-reading"
        >
          <BrandIcon name={judge} category="JUDGE" size={30} />
          <span
            className="line-clamp-2 text-start font-semibold [overflow-wrap:anywhere]"
            title={judge}
          >
            {judge}
          </span>
          <span className="h-2.5 rounded-full bg-line">
            <span
              style={{ width: Math.min(1, Math.max(0, ratio)) * 100 + "%" }}
              className="block h-full rounded-full bg-accent"
            />
          </span>
          <strong className="text-end tabular-nums">
            {+(ratio * 100).toFixed(1)}%
          </strong>
        </button>
      ))}
    </div>
  );
}
export function ArenaExplorer({
  data,
  children,
}: {
  data: JudgeArena;
  children: (criterion: string, judge: string) => React.ReactNode;
}) {
  const [choice, pick] = useState("");
  const [focus, select] = useState("");
  const row =
    data.criteria.find((r) => r.criterion === choice) ?? data.criteria[0];
  if (!row) return null;
  const panel = Object.keys(row.scores);
  const chosen = panel.includes(focus) ? focus : panel[0];
  return (
    <div className="space-y-4">
      <div
        role="group"
        aria-label="Judged criteria"
        className="flex flex-wrap gap-1.5"
      >
        {data.criteria.map((r) => (
          <button
            key={r.criterion}
            type="button"
            onClick={() => pick(r.criterion)}
            aria-pressed={row === r}
            className="rounded-lg border border-line px-3 py-2 text-[13px] font-medium hover:border-accent aria-pressed:border-accent aria-pressed:bg-accent-soft aria-pressed:text-accent"
          >
            {r.criterion}
          </button>
        ))}
      </div>
      <div className="grid items-center gap-4 sm:grid-cols-[132px_minmax(0,1fr)]">
        <div className="hidden text-center sm:block">
          <Sketch scene="judge" />
          <p className="text-[13px] font-medium">
            {panel.length > 1
              ? (row.range * 100).toFixed(1) + " pp apart"
              : panel.length
                ? "One score"
                : "No scores"}
          </p>
        </div>
        <div>
          <JudgeChart scores={row.scores} selection={chosen} select={select} />
          <p className="mt-2 text-xs text-ink-muted">
            {panel.length === 0
              ? "No judge score was recorded for this criterion."
              : panel.length === 1
                ? "One judge score was recorded for this criterion."
                : "Highest and lowest scores differ by " +
                  (row.range * 100).toFixed(1) +
                  " percentage points. Select a judge to inspect its reasoning."}
          </p>
        </div>
      </div>
      {chosen && (
        <div
          key={row.criterion + ":" + chosen}
          className="animate-rise"
          aria-live="polite"
        >
          {children(row.criterion, chosen)}
        </div>
      )}
    </div>
  );
}

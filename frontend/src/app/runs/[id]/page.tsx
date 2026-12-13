"use client";

import { SceneHeader } from "@/components/extension-header";
import { ClipboardCheck, Clock3 } from "lucide-react";
import { Notice } from "@/components/notice";
import { Icon } from "@/components/icon";
import { actionLink } from "@/components/cohort-controls";
import Link from "next/link";
import dynamic from "next/dynamic";
import type { LabeledRun } from "../types";
import { use, useState } from "react";
import useSWR from "swr";
import clsx from "clsx";

import { RunActionsMenu } from "@/components/panels/run-actions-menu";
import {
  ScoreCorrection,
  useScoreCorrection,
} from "@/components/panels/score-correction";
import {
  fetcher,
  type CriterionScore,
  type FeedbackEntry,
  type JudgeArena,
  type Me,
  type Report,
  type TimelineEntry,
} from "@/lib/api";
import {
  Card,
  ConfidenceBar,
  Empty,
  ErrorNote,
  KindBadge,
  Loading,
  ModalityTag,
  SeverityBadge,
  StatusPill,
  Stat,
  formatPoints,
} from "@/components/primitives";

const SandboxDesktop = dynamic(
  () => import("@/components/panels/desktop").then((mod) => mod.SandboxDesktop),
  { loading: () => <Loading label="Opening desktop" /> },
);
const RunTests = dynamic(
  () => import("@/components/panels/run-evidence").then((mod) => mod.RunTests),
  { loading: () => <Loading label="Loading test results" /> },
);
const Verdicts = dynamic(
  () => import("@/components/panels/run-evidence").then((mod) => mod.Verdicts),
  { loading: () => <Loading label="Loading judgments" /> },
);
const AgentActivity = dynamic(
  () =>
    import("@/components/panels/run-evidence").then((mod) => mod.AgentActivity),
  { loading: () => <Loading label="Loading agent activity" /> },
);

import {
  RunFlow,
  ScoreInspector,
  ArenaExplorer,
  type RunView as Tab,
} from "@/components/result-flow";

export default function RunDetail({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const [tab, setTab] = useState<Tab>("breakdown");
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  const canReadEvidence = can("run.read");
  const canOverride = can("run.override");

  const {
    data: run,
    error,
    isLoading,
    isValidating,
    mutate,
  } = useSWR<LabeledRun>(`/runs/${id}/`, fetcher, {
    refreshInterval: (latest) =>
      latest &&
      ["completed", "failed", "needs_review", "cancelled"].includes(
        latest.status,
      )
        ? 0
        : 3000,
  });

  if (error)
    return (
      <ErrorNote
        error={error}
        title="Couldn’t load the grading run"
        onRetry={() => void mutate()}
        retrying={isValidating}
      />
    );
  if (isLoading || !run) return <Loading />;

  const grade = run.grade;
  const live = !["completed", "failed", "needs_review", "cancelled"].includes(
    run.status,
  );

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center gap-4 text-[13px] font-medium text-accent">
        <Link href="/runs" className="hover:underline">
          Back to all runs
        </Link>
        {canReadEvidence && (
          <Link href="/review" className="hover:underline">
            Review queue
          </Link>
        )}
      </div>
      <SceneHeader
        scene={run.is_pipeline ? "pipeline" : "trace"}
        className="flex flex-wrap items-start justify-between gap-4"
      >
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight">
              {run.assignment_title
                ? `${run.learner_name || "Anonymous"} · ${run.assignment_title}`
                : `${run.is_pipeline ? "Pipeline" : "Run"} · ${id.slice(0, 8)}`}
            </h1>
            <StatusPill status={run.status} />
          </div>
          <p className="mt-1 text-sm text-ink-muted">
            {run.assignment_title &&
              `${run.is_pipeline ? "Pipeline" : "Run"} ${id.slice(0, 8)} · `}
            {run.progress.done} of {run.progress.total} steps
            {run.duration_ms !== null &&
              ` · ${(run.duration_ms / 1000).toFixed(1)}s`}
            {canReadEvidence && ` · $${Number(run.total_cost_usd).toFixed(4)}`}
          </p>
          {live && (
            <progress
              aria-label="Grading progress"
              className="mt-3 h-1.5 w-full max-w-sm accent-[rgb(var(--accent))]"
              max={run.progress.total || 1}
              value={run.progress.total ? run.progress.done : undefined}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(can("submission.read") || can("submission.read_own")) && (
            <Link
              href={`/submissions?id=${run.submission}`}
              className={actionLink}
            >
              <Icon name="paper" size={16} /> View submission
            </Link>
          )}
          {(can("run.execute") || canOverride) && (
            <RunActionsMenu run={run} onChanged={() => mutate()} />
          )}
        </div>
      </SceneHeader>

      {run.error && (
        <ErrorNote title="Grading stopped" error={new Error(run.error)} />
      )}

      {run.awaiting_dispatch && (
        <Notice icon={Clock3} title="Waiting for the grading queue">
          Your grading request is saved. GradeLLM will send it to a worker when
          the queue is available.
        </Notice>
      )}

      {grade && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat
              label="Score"
              value={formatPoints(grade.total_points, grade.max_points)}
              hint={`${grade.percentage.toFixed(0)}%`}
              tone={grade.passed ? "ok" : "bad"}
            />
            <Stat label="Grade" value={grade.letter} />
            <Stat
              label="Confidence"
              value={`${Math.round(grade.confidence * 100)}%`}
              hint={`likely ${grade.interval_low.toFixed(1)}–${grade.interval_high.toFixed(1)}`}
              tone={
                grade.confidence >= 0.8
                  ? "ok"
                  : grade.confidence >= 0.6
                    ? "warn"
                    : "bad"
              }
            />
            <Stat
              label="Outcome"
              value={grade.passed ? "Pass" : "Fail"}
              tone={grade.passed ? "ok" : "bad"}
              hint={grade.released_at ? "released" : "not released"}
            />
          </div>

          {grade.needs_human_review && !grade.released_at && (
            <Notice
              tone="warning"
              title="Held for human review"
              icon={ClipboardCheck}
              role="alert"
            >
              {grade.review_reasons.length > 0 ? (
                <ul className="list-disc space-y-0.5 ps-4">
                  {grade.review_reasons.map((reason, index) => (
                    <li key={index}>{reason}</li>
                  ))}
                </ul>
              ) : (
                "Check the score and evidence before releasing this result."
              )}
            </Notice>
          )}

          {grade.adjustments.length > 0 && (
            <Card title="Adjustments" subtitle="Applied after aggregation">
              <ul className="space-y-1 text-sm">
                {grade.adjustments.map((adjustment, index) => (
                  <li key={index} className="text-ink-muted">
                    <span className="font-medium text-ink">
                      {(
                        adjustment.type ??
                        adjustment.kind ??
                        "adjustment"
                      ).replace(/_/g, " ")}
                    </span>{" "}
                    {adjustment.type === "human_override" && (
                      <span>
                        {" "}
                        · {adjustment.criterion} · {adjustment.from} to{" "}
                        {adjustment.to} pts
                      </span>
                    )}{" "}
                    — {adjustment.reason}
                    {adjustment.points !== undefined &&
                      ` (${adjustment.kind && adjustment.points > 0 ? "+" : "−"}${Math.abs(adjustment.points).toFixed(1)} points)`}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}

      {canReadEvidence && (
        <RunFlow
          tab={tab}
          change={setTab}
          run={run}
          desktop={can("run.execute") && can("submission.read")}
        />
      )}

      {canReadEvidence && tab === "breakdown" && (
        <Breakdown
          runId={id}
          scores={run.criterion_scores}
          released={!!grade?.released_at}
          canOverride={canOverride && !!grade}
        />
      )}
      {canReadEvidence && tab === "tests" && (
        <RunTests
          key={String(live)}
          runId={id}
          scores={run.criterion_scores}
          live={live}
        />
      )}
      {canReadEvidence && tab === "agents" && (
        <AgentActivity
          key={String(live)}
          runId={id}
          live={live}
          scores={run.criterion_scores}
        />
      )}
      {canReadEvidence &&
        tab === "desktop" &&
        can("run.execute") &&
        can("submission.read") && <SandboxDesktop runId={id} />}
      {canReadEvidence && tab === "evidence" && (
        <Timeline runId={id} live={live} />
      )}
      {canReadEvidence && tab === "judges" && <Judges runId={id} live={live} />}
      {(tab === "feedback" || (me && !canReadEvidence)) && (
        <Feedback runId={id} />
      )}
    </div>
  );
}

function Breakdown({
  runId,
  scores,
  released,
  canOverride,
}: {
  canOverride: boolean;
  runId: string;
  scores: CriterionScore[];
  released: boolean;
}) {
  if (scores.length === 0) return <Empty>No scores yet.</Empty>;

  return (
    <div className="space-y-4">
      <ScoreInspector scores={scores} />
      {scores.map((score) => (
        <div
          key={runId + "/" + score.criterion_key}
          id={"points-" + score.criterion_key}
          className="scroll-mt-16"
          tabIndex={-1}
        >
          <CriterionCard
            runId={runId}
            score={score}
            canOverride={canOverride}
            released={released}
          />
        </div>
      ))}
    </div>
  );
}

function CriterionCard({
  runId,
  score,
  released,
  canOverride,
}: {
  canOverride: boolean;
  runId: string;
  score: CriterionScore;
  released: boolean;
}) {
  const [details, setDetails] = useState(false);
  const correction = useScoreCorrection(runId, score);

  return (
    <Card
      title={score.criterion_title}
      subtitle={
        score.needs_review ? `Needs review — ${score.review_reason}` : undefined
      }
      action={
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold tabular-nums">
            {score.points} / {score.max_points}
          </span>
          {canOverride && (
            <button
              type="button"
              disabled={correction.saving}
              onClick={correction.toggle}
              className="text-xs text-accent hover:underline"
            >
              {correction.open ? "Cancel" : "Override"}
            </button>
          )}
          {correction.saved && (
            <span role="status" className="text-xs text-ok">
              Corrected
            </span>
          )}
        </div>
      }
      className={score.needs_review ? "border-warn/40" : undefined}
    >
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <span className="text-xs text-ink-muted">Confidence</span>
        <div className="min-w-24 flex-1">
          <ConfidenceBar value={score.confidence} />
        </div>
        {score.disagreement > 0.05 && (
          <span
            className="text-xs text-warn"
            title="Standard deviation across independent judges"
          >
            judges differ by {(score.disagreement * 100).toFixed(0)}%
          </span>
        )}
      </div>

      {canOverride && correction.open && (
        <ScoreCorrection
          key={score.points + "/" + score.max_points}
          score={score}
          correction={correction}
          released={released}
        />
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink-faint">
              <th className="pb-1.5 font-medium">Source</th>
              <th className="pb-1.5 text-right font-medium">Reading</th>
              <th className="pb-1.5 text-right font-medium">Weight</th>
              <th className="hidden pb-1.5 text-right font-medium sm:table-cell">
                Observations
              </th>
              <th className="pb-1.5 text-right font-medium">Points</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {score.breakdown.modalities.map((modality) => (
              <tr key={modality.modality}>
                <td className="py-1.5">
                  <ModalityTag modality={modality.modality} />
                </td>
                <td className="py-1.5 text-right tabular-nums">
                  {(modality.ratio * 100).toFixed(0)}%
                </td>
                <td className="py-1.5 text-right tabular-nums text-ink-muted">
                  {(modality.weight * 100).toFixed(0)}%
                </td>
                <td className="hidden py-1.5 text-right tabular-nums text-ink-muted sm:table-cell">
                  {modality.evidence_count}
                </td>
                <td className="py-1.5 text-right font-medium tabular-nums">
                  {Number(
                    (
                      modality.ratio *
                      modality.weight *
                      score.max_points
                    ).toFixed(2),
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-ink-muted">
        Estimated contribution = reading × weight × {score.max_points} available
        points, before adjustments.
      </p>
      {score.breakdown.blocked && (
        <p className="mt-2 text-sm font-medium text-bad">
          A required check blocked this score.
        </p>
      )}
      {!!score.penalty_applied && (
        <p className="text-sm text-bad">Penalty −{score.penalty_applied} pts</p>
      )}
      {!!score.bonus_applied && (
        <p className="text-sm text-ok">Bonus +{score.bonus_applied} pts</p>
      )}
      {score.breakdown.modalities.some((m) => m.modality === "judge") && (
        <details
          className="disclosure-row mt-3 border-t border-line"
          onToggle={(e) => setDetails(e.currentTarget.open)}
        >
          <summary>
            <Icon name="judges" size={16} className="text-ink-muted" />
            Judge scores and reasoning
          </summary>
          {details && (
            <Verdicts runId={runId} criterion={score.criterion_key} />
          )}
        </details>
      )}
      {score.breakdown.errors.length > 0 && (
        <details className="disclosure-error mt-2 text-[13px]">
          <summary>
            <Icon name="warning" size={16} />
            <span>
              {score.breakdown.errors.length} analysis{" "}
              {score.breakdown.errors.length === 1 ? "step" : "steps"} failed
            </span>
          </summary>
          <ul className="disclosure-body space-y-2">
            {score.breakdown.errors.map((message, i) => (
              <li key={i} className="whitespace-pre-wrap">
                {message}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function Timeline({ runId, live }: { runId: string; live: boolean }) {
  const [onlyDeterministic, setOnlyDeterministic] = useState(false);
  const { data, error, isLoading } = useSWR<TimelineEntry[]>(
    `/runs/${runId}/timeline/`,
    fetcher,
    { refreshInterval: live ? 4000 : 0 },
  );

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;

  const entries = onlyDeterministic
    ? data.filter((entry) => entry.is_deterministic)
    : data;

  return (
    <Card
      title="Evidence timeline"
      subtitle={`${data.length} observations, in the order they were made`}
      action={
        <label className="flex items-center gap-2 text-xs text-ink-muted">
          <input
            type="checkbox"
            checked={onlyDeterministic}
            onChange={(event) => setOnlyDeterministic(event.target.checked)}
          />
          Deterministic only
        </label>
      }
    >
      {entries.length === 0 ? (
        <Empty>No evidence recorded.</Empty>
      ) : (
        <ol className="space-y-2">
          {entries.map((entry) => (
            <li
              key={entry.id}
              className="flex gap-3 rounded-md border border-line px-3 py-2"
            >
              <div className="flex shrink-0 flex-col gap-1 pt-0.5">
                <KindBadge kind={entry.kind} />
                <ModalityTag modality={entry.modality} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <code className="font-mono text-xs text-ink-muted">
                    {entry.key}
                  </code>
                  <SeverityBadge severity={entry.severity} />
                </div>
                <p className="mt-0.5 text-sm">{entry.summary}</p>
                <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-ink-faint">
                  <span className="font-mono">{entry.producer}</span>
                  {entry.asset && <span>{entry.asset}</span>}
                  {typeof entry.locator?.line === "number" && (
                    <span>line {String(entry.locator.line)}</span>
                  )}
                  {entry.criterion && <span>{entry.criterion}</span>}
                  {entry.duration_ms > 0 && <span>{entry.duration_ms}ms</span>}
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function Judges({ runId, live }: { runId: string; live: boolean }) {
  const { data, error, isLoading } = useSWR<JudgeArena>(
    `/runs/${runId}/judge-arena/`,
    fetcher,
    { refreshInterval: live ? 4000 : 0 },
  );

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;
  if (!data.criteria.length)
    return (
      <Card title="Judge arena">
        <Empty>
          {live
            ? "Waiting for the first judgment."
            : "No judge scores were recorded for this submission. Check the evidence timeline for unavailable judges, refusals or failed calls."}
        </Empty>
      </Card>
    );
  return (
    <Card
      title="Judge arena"
      subtitle={
        data.judges.length +
        " " +
        (data.judges.length === 1 ? "judge" : "judges") +
        " · " +
        data.criteria.length +
        (data.criteria.length === 1 ? " scored criterion" : " scored criteria")
      }
    >
      <ArenaExplorer data={data}>
        {(criterion, judge) => (
          <Verdicts
            runId={runId}
            criterion={criterion}
            judge={judge}
            live={live}
          />
        )}
      </ArenaExplorer>
    </Card>
  );
}

function Feedback({ runId }: { runId: string }) {
  const { data, error, isLoading } = useSWR<Report>(
    `/runs/${runId}/report/`,
    fetcher,
  );

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;

  const dir = data.is_rtl ? "rtl" : "ltr";

  return (
    <div className="space-y-4" dir={dir} lang={data.language}>
      <Card title="Summary">
        <p className="whitespace-pre-line text-sm leading-relaxed">
          {data.summary}
        </p>
      </Card>

      <FeedbackList title="Strengths" tone="ok" entries={data.body.strengths} />
      <FeedbackList
        title="What cost marks"
        tone="bad"
        entries={data.body.weaknesses}
      />
      <FeedbackList
        title="Suggestions"
        tone="accent"
        entries={data.body.suggestions}
      />
      {data.body.notes.length > 0 && (
        <FeedbackList title="Notes" tone="warn" entries={data.body.notes} />
      )}
    </div>
  );
}

function FeedbackList({
  title,
  tone,
  entries,
}: {
  title: string;
  tone: "ok" | "bad" | "warn" | "accent";
  entries: FeedbackEntry[];
}) {
  if (entries.length === 0) return null;

  const borderTone = {
    ok: "border-s-ok",
    bad: "border-s-bad",
    warn: "border-s-warn",
    accent: "border-s-accent",
  }[tone];

  return (
    <Card title={title}>
      <ul className="space-y-3">
        {entries.map((entry, index) => (
          <li key={index} className={clsx("border-s-2 ps-3", borderTone)}>
            <p className="text-sm">{entry.body}</p>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
              {entry.points_impact !== 0 && (
                <span className="text-xs font-medium tabular-nums text-bad">
                  {entry.points_impact.toFixed(1)} points
                </span>
              )}
              {entry.citations.map((citation) => (
                <span
                  key={citation.id}
                  title={`${citation.summary} — ${citation.producer}`}
                  className="inline-flex items-center gap-1 rounded-md bg-surface-sunken px-1.5 py-0.5 font-mono text-[10px] text-ink-muted"
                >
                  {citation.key}
                  {typeof citation.locator?.line === "number" &&
                    `:${String(citation.locator.line)}`}
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

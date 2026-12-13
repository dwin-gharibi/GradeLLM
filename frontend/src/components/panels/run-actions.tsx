"use client";

import { ConfidenceBar, StatusPill } from "@/components/primitives";
import { Button, FormErrors, useWrite } from "@/components/panels/form";
import { ScoreCorrection, useScoreCorrection } from "./score-correction";
import { RunActionsMenu } from "@/components/panels/run-actions-menu";
import { type CriterionScore, type Run } from "@/lib/api";
import { formatDuration } from "@/lib/panels";

export function RunActions({
  run,
  onChanged,
}: {
  run: Run;
  onChanged: () => void;
}) {
  const { error } = useWrite();
  const grade = run.grade;

  return (
    <div className="space-y-3">
      <FormErrors error={error} />
      <div className="flex flex-wrap items-center gap-3">
        <StatusPill status={run.status} />
        {run.duration_ms !== null && (
          <span className="text-xs text-ink-muted">
            {formatDuration(run.duration_ms)}
          </span>
        )}
        {grade && (
          <span className="text-xs text-ink-muted">
            {grade.total_points.toFixed(1)} / {grade.max_points.toFixed(0)} ·{" "}
            {grade.letter}
          </span>
        )}
        {grade?.released_at && (
          <span className="rounded bg-ok-soft px-2 py-0.5 text-[11px] font-medium text-ok">
            released
          </span>
        )}

        <span className="ms-auto">
          <RunActionsMenu run={run} onChanged={onChanged} />
        </span>
      </div>
    </div>
  );
}

export function OverrideForm({
  runId,
  score,
  released = false,
  onChanged,
}: {
  runId: string;
  score: CriterionScore;
  released?: boolean;
  onChanged: () => void;
}) {
  const correction = useScoreCorrection(runId, score, onChanged);

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span className="text-sm text-ink">{score.criterion_title}</span>
          <span className="ms-2 text-xs tabular-nums text-ink-muted">
            {score.points} / {score.max_points}
          </span>
        </span>
        <span className="w-32">
          <ConfidenceBar value={score.confidence} />
        </span>
        <Button disabled={correction.saving} onClick={correction.toggle}>
          {correction.open ? "Cancel" : "Override"}
        </Button>
        {correction.saved && !correction.open && (
          <span role="status" className="text-xs text-ok">
            Corrected
          </span>
        )}
      </div>

      {correction.open && (
        <ScoreCorrection
          key={score.points + "/" + score.max_points}
          score={score}
          correction={correction}
          released={released}
          compare
        />
      )}
    </div>
  );
}

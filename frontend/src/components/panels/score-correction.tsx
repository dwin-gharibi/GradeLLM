"use client";

import { useState } from "react";
import { useSWRConfig } from "swr";
import type { CriterionScore } from "@/lib/api";
import { write } from "@/lib/panels";
import {
  Button,
  Field,
  FormErrors,
  TextInput,
  Toggle,
  fieldErrors,
  useWrite,
} from "./form";

export function useScoreCorrection(
  runId: string,
  score: CriterionScore,
  onChanged?: () => void,
) {
  const target = runId + "/" + score.criterion_key;
  const [editing, setEditing] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const { saving, error, reset, run } = useWrite();
  const { mutate } = useSWRConfig();
  const open = editing === target;

  function toggle() {
    if (saving) return;
    reset();
    setSaved(null);
    setEditing(open ? null : target);
  }

  async function save(points: number, reason: string, calibrate: boolean) {
    if (!open || saving) return;
    const result = await run(() =>
      write.overrideScore(
        runId,
        score.criterion_key,
        points,
        reason,
        calibrate,
      ),
    );
    if (!result) return;
    setEditing(null);
    setSaved(target);
    const path = "/runs/" + runId + "/";
    void mutate(path + "report/", undefined);
    void mutate(path + "timeline/", undefined);
    if ("run" in result && result.run) void mutate(path, result.run);
    else void mutate(path);
    onChanged?.();
  }

  return { open, toggle, saving, save, error, saved: saved === target };
}

export function ScoreCorrection({
  score,
  correction,
  released,
  compare = false,
}: {
  score: CriterionScore;
  correction: ReturnType<typeof useScoreCorrection>;
  released: boolean;
  compare?: boolean;
}) {
  const [points, setPoints] = useState(String(score.points));
  const [reason, setReason] = useState("");
  const [calibrate, setCalibrate] = useState(true);
  const { saving, error, save } = correction;
  const value = Number(points);
  const inRange =
    !!points.trim() &&
    Number.isFinite(value) &&
    value >= 0 &&
    value <= score.max_points;
  const valid = inRange && Array.from(reason.trim()).length >= 8;
  const range = `Enter a score from 0 to ${score.max_points}.`;

  return (
    <fieldset
      disabled={saving}
      className="my-3 min-w-0 space-y-3 rounded-md bg-surface-muted p-3"
    >
      <legend className="sr-only">Correct {score.criterion_title}</legend>
      {released && (
        <p className="text-[13px] font-medium text-warn">
          Saving this correction withdraws the released report. Release the
          grade again so the learner can see the updated feedback.
        </p>
      )}
      <FormErrors error={error} />
      <div className="grid gap-3 sm:grid-cols-[9rem_minmax(0,1fr)]">
        <Field
          label="New score"
          hint={range}
          errors={inRange ? fieldErrors(error, "points") : [range]}
        >
          {(props) => (
            <TextInput
              {...props}
              type="number"
              step="any"
              min={0}
              max={score.max_points}
              required
              value={points}
              onChange={(event) => setPoints(event.target.value)}
            />
          )}
        </Field>
        <Field
          label="Reason"
          hint="Use at least 8 characters. The reason stays with the original score for any appeal."
          errors={fieldErrors(error, "reason")}
        >
          {(props) => (
            <TextInput
              {...props}
              required
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Why are you changing this?"
            />
          )}
        </Field>
      </div>
      {compare ? (
        <Toggle
          label="Feed this correction back into judge calibration"
          checked={calibrate}
          onChange={setCalibrate}
          hint="Turn off for a one-time exception."
        />
      ) : (
        <p className="text-xs text-ink-muted">
          GradeLLM uses this correction to calibrate judges.
        </p>
      )}
      <Button
        tone="primary"
        disabled={saving || !valid}
        onClick={() => {
          if (valid) void save(value, reason.trim(), calibrate);
        }}
      >
        {saving ? "Saving…" : compare ? "Apply correction" : "Save"}
      </Button>
    </fieldset>
  );
}

"use client";

import { useId, useState } from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";

import { useCohortAccess } from "@/components/cohort-controls";
import { Menu } from "@/components/ui/menu";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { ExportDialog } from "@/components/panels/export-dialog";
import { useAction } from "@/lib/use-action";
import { runActions, type Estimate } from "@/lib/actions";
import { fetcher, type Capabilities, type Run } from "@/lib/api";

type Open =
  null | "requeue" | "rejudge" | "cancel" | "release" | "hold" | "export";

const IN_FLIGHT = new Set(["pending", "detecting", "running", "aggregating"]);
const MIN_REASON_LENGTH = 8;

export function RunActionsMenu({
  run,
  onChanged,
}: {
  run: Run;
  onChanged?: () => void;
}) {
  const [open, setOpen] = useState<Open>(null);
  const router = useRouter();
  const action = useAction<{ run: Run }>();
  const { can } = useCohortAccess();

  const inFlight = IN_FLIGHT.has(run.status);
  const graded = run.status === "completed" || run.status === "needs_review";
  const canOverride = can("run.override");
  const released = Boolean(run.grade?.released_at);
  const releaseDisabled = !canOverride
    ? "Your role cannot release grades."
    : released
      ? "This grade is already released."
      : !graded || !run.grade
        ? "This run has no final grade to release."
        : undefined;
  const holdDisabled = !canOverride
    ? "Your role cannot hold grades."
    : !released
      ? "This grade has not been released."
      : undefined;

  const refresh = () => {
    onChanged?.();
    router.refresh();
  };

  const revalidate = [
    `/runs/${run.id}/`,
    (key: string) => key.startsWith("/runs") || key.startsWith("/review-queue"),
  ];

  return (
    <>
      <Menu
        label="Run actions"
        items={[
          {
            id: "requeue",
            label: "Requeue",
            hint: "Grade this submission again from the start",
            disabled: inFlight,
            disabledReason: "This run is still going.",
            run: () => setOpen("requeue"),
          },
          {
            id: "rejudge",
            label: "Re-judge",
            hint: "Keep the measurements, ask the panel again",
            disabled: inFlight || run.is_pipeline,
            disabledReason: run.is_pipeline
              ? "Use Requeue to rerun the pipeline in order."
              : "This run is still going.",
            run: () => setOpen("rejudge"),
          },
          {
            id: "cancel",
            label: "Cancel",
            tone: "danger",
            disabled: !inFlight,
            disabledReason: "This run already finished.",
            run: () => setOpen("cancel"),
          },
          {
            id: "release",
            label: "Release the grade",
            hint: "Share the current score and feedback with the learner",
            disabled: Boolean(releaseDisabled),
            disabledReason: releaseDisabled,
            run: () => setOpen("release"),
          },
          {
            id: "export",
            label: "Export…",
            hint: "A report, the evidence, or the raw snapshot",
            run: () => setOpen("export"),
          },
          {
            id: "hold",
            label: "Send back for review",
            disabled: Boolean(holdDisabled),
            disabledReason: holdDisabled,
            run: () => setOpen("hold"),
          },
        ]}
      />

      <RequeueDialog
        run={run}
        open={open === "requeue"}
        onClose={() => setOpen(null)}
        busy={action.busy}
        onConfirm={(bustCache, reason) =>
          action
            .run(
              () =>
                runActions.requeue(run.id, { bust_cache: bustCache, reason }),
              {
                success: "Requeued. The new run is in the queue.",
                failure: "Could not requeue this run",
                revalidate,
                onDone: () => {
                  setOpen(null);
                  refresh();
                },
              },
            )
            .then(() => undefined)
        }
      />

      <RejudgeDialog
        run={run}
        open={open === "rejudge"}
        onClose={() => setOpen(null)}
        busy={action.busy}
        onConfirm={(selected, reason) =>
          action
            .run(
              () => runActions.rejudge(run.id, { judges: selected, reason }),
              {
                success: "Re-judged. The grade has been recalculated.",
                failure: "Could not re-judge this run",
                revalidate,
                onDone: () => {
                  setOpen(null);
                  refresh();
                },
              },
            )
            .then(() => undefined)
        }
      />

      <ConfirmDialog
        open={open === "cancel"}
        onClose={() => setOpen(null)}
        busy={action.busy}
        tone="danger"
        title="Cancel this run"
        confirmLabel="Cancel the run"
        consequence="Work already finished is kept as evidence; anything still to come will not happen. The submission stays ungraded until it is requeued."
        onConfirm={() =>
          void action.run(() => runActions.cancel(run.id), {
            success: "Cancelled.",
            failure: "Could not cancel this run",
            revalidate,
            onDone: () => {
              setOpen(null);
              refresh();
            },
          })
        }
      />

      {open === "release" && (
        <ReasonDialog
          key={run.id}
          onClose={() => setOpen(null)}
          busy={action.busy}
          disabledReason={releaseDisabled}
          title="Release this grade"
          description={`${run.grade?.needs_human_review ? "This grade was flagged for review. " : ""}The learner can see the score and feedback immediately. Connected services may receive the result even if you later put it on hold.`}
          prompt="Why is this grade ready to release?"
          placeholder="I checked the evidence against the rubric and confirmed the score."
          confirmLabel="Release"
          onConfirm={(reason) =>
            action
              .run(() => runActions.release(run.id, { reason }), {
                success: "Released.",
                failure: "Could not release this grade",
                revalidate,
                undo: {
                  label: "Send back for review",
                  run: () =>
                    runActions
                      .hold(run.id, {
                        reason: "Undone immediately after release.",
                      })
                      .then(refresh),
                },
                onDone: () => {
                  setOpen(null);
                  refresh();
                },
              })
              .then(() => undefined)
          }
        />
      )}

      <ExportDialog
        open={open === "export"}
        onClose={() => setOpen(null)}
        scope="run"
        id={run.id}
        subject={`run ${run.id.slice(0, 8)}`}
      />

      {open === "hold" && (
        <ReasonDialog
          key={run.id}
          onClose={() => setOpen(null)}
          busy={action.busy}
          disabledReason={holdDisabled}
          title="Send back for review"
          description="The grade returns to the review queue and stops being visible to the learner."
          prompt="What needs another look?"
          placeholder="The judge panel disagreed by 22 points on correctness and I want a second reader."
          confirmLabel="Send back"
          onConfirm={(reason) =>
            action
              .run(() => runActions.hold(run.id, { reason }), {
                success: "Back in the review queue.",
                failure: "Could not hold this grade",
                revalidate,
                onDone: () => {
                  setOpen(null);
                  refresh();
                },
              })
              .then(() => undefined)
          }
        />
      )}
    </>
  );
}

function RequeueDialog({
  run,
  open,
  onClose,
  onConfirm,
  busy,
}: {
  run: Run;
  open: boolean;
  onClose: () => void;
  onConfirm: (bustCache: boolean, reason: string) => Promise<void>;
  busy: boolean;
}) {
  const [bustCache, setBustCache] = useState(false);
  const [reason, setReason] = useState("");
  const estimate = useEstimate(run.id, "requeue", open);

  return (
    <ConfirmDialog
      open={open}
      onClose={onClose}
      busy={busy}
      title="Requeue this run"
      description="A fresh run against the same submission and rubric."
      confirmLabel="Requeue"
      consequence={<EstimateLine estimate={estimate} cached={!bustCache} />}
      onConfirm={() => onConfirm(bustCache, reason)}
    >
      <label className="flex items-start gap-2 text-[13px] text-ink">
        <input
          type="checkbox"
          checked={bustCache}
          onChange={(event) => setBustCache(event.target.checked)}
          className="mt-0.5 h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
        />
        <span>
          Ignore the step cache
          <span className="mt-0.5 block text-[12px] text-ink-muted">
            Every worker runs again, including the sandboxes. Use this when the
            grader changed, not when the submission did — a changed submission
            already misses the cache.
          </span>
        </span>
      </label>
      <ReasonField
        value={reason}
        onChange={setReason}
        label="Reason (recorded on the run)"
      />
    </ConfirmDialog>
  );
}

function RejudgeDialog({
  run,
  open,
  onClose,
  onConfirm,
  busy,
}: {
  run: Run;
  open: boolean;
  onClose: () => void;
  onConfirm: (judges: string[], reason: string) => Promise<void>;
  busy: boolean;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const estimate = useEstimate(run.id, "rejudge", open, selected);
  const capabilities = useSWR<Capabilities>(
    open ? "/capabilities/" : null,
    fetcher,
  );
  const usable = (capabilities.data?.judges ?? []).filter(
    (judge) => judge.available,
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!busy}
      closeOnBackdrop={false}
      title="Re-judge this run"
      description="The measurements are kept. Only the panel is asked again, and the grade is recalculated from the result."
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy || selected.length === 0}
            onClick={() => void onConfirm(selected, reason)}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {busy ? "Re-judging…" : "Re-judge"}
          </button>
        </>
      }
    >
      <p className="label pb-2">Panel</p>
      {!capabilities.data && !capabilities.error ? (
        <p className="text-[13px] text-ink-muted">
          Checking which judges can run…
        </p>
      ) : usable.length === 0 ? (
        <p className="well px-3 py-2 text-[12.5px] text-ink-muted">
          No judge has a credential in this deployment, so there is nothing to
          ask. See Capabilities for what is missing.
        </p>
      ) : (
        <ul className="space-y-1">
          {usable.map((judge) => (
            <li key={judge.name}>
              <label className="flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] hover:bg-surface-muted">
                <input
                  type="checkbox"
                  checked={selected.includes(judge.name)}
                  onChange={(event) =>
                    setSelected((current) =>
                      event.target.checked
                        ? [...current, judge.name]
                        : current.filter((name) => name !== judge.name),
                    )
                  }
                  className="h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
                />
                <span className="font-mono text-[12.5px]">{judge.name}</span>
              </label>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 rounded-lg border border-line bg-surface-sunken px-3.5 py-3 text-[13px] text-ink-muted">
        <EstimateLine estimate={estimate} cached={false} />
      </div>

      <ReasonField
        value={reason}
        onChange={setReason}
        label="Reason (recorded on the run)"
      />
    </Dialog>
  );
}

function useEstimate(
  runId: string,
  action: string,
  open: boolean,
  judges?: string[],
) {
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [failed, setFailed] = useState(false);
  const key = `${action}:${(judges ?? []).join(",")}`;
  const [lastKey, setLastKey] = useState("");

  if (open && key !== lastKey) {
    setLastKey(key);
    setEstimate(null);
    setFailed(false);
    runActions
      .estimate(runId, action, judges)
      .then(setEstimate)
      .catch(() => setFailed(true));
  }

  return failed ? "unavailable" : estimate;
}

function EstimateLine({
  estimate,
  cached,
}: {
  estimate: Estimate | null | "unavailable";
  cached: boolean;
}) {
  if (estimate === "unavailable") {
    return <>The cost of this could not be estimated.</>;
  }
  if (!estimate) return <>Working out what this will cost…</>;

  const money =
    estimate.cost_usd === 0
      ? "nothing"
      : `about $${estimate.cost_usd.toFixed(2)}`;
  const seconds =
    estimate.duration_s && estimate.duration_s > 0
      ? `, and take roughly ${Math.round(estimate.duration_s)}s`
      : "";
  return (
    <>
      This will spend {money}
      {seconds}.
      {cached ? " Cached steps will be replayed rather than re-run." : ""}
      {estimate.basis && (
        <span className="mt-1 block text-[11.5px] text-ink-faint">
          {estimate.basis}
        </span>
      )}
    </>
  );
}

function ReasonField({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <div className="mt-4">
      <label className="label block">{label}</label>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        rows={2}
        className="mt-1.5 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-1.5 text-[13px] text-ink outline-none focus:border-accent/60 focus:shadow-glow"
      />
    </div>
  );
}

function ReasonDialog({
  onClose,
  onConfirm,
  title,
  description,
  prompt,
  placeholder,
  confirmLabel,
  busy,
  disabledReason,
}: {
  onClose: () => void;
  onConfirm: (reason: string) => Promise<void>;
  title: string;
  description: string;
  prompt: string;
  placeholder: string;
  confirmLabel: string;
  busy: boolean;
  disabledReason?: string;
}) {
  const fieldId = useId();
  const [reason, setReason] = useState("");
  const tooShort = Array.from(reason.trim()).length < MIN_REASON_LENGTH;

  return (
    <Dialog
      open
      onClose={onClose}
      dismissable={!busy}
      closeOnBackdrop={false}
      title={title}
      description={description}
      size="sm"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy || tooShort || Boolean(disabledReason)}
            onClick={() => void onConfirm(reason.trim())}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {busy ? "Working…" : confirmLabel}
          </button>
        </>
      }
    >
      <label className="label block" htmlFor={fieldId}>
        {prompt}
      </label>
      <textarea
        id={fieldId}
        aria-describedby={`${fieldId}-hint`}
        disabled={busy || Boolean(disabledReason)}
        required
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        rows={3}
        placeholder={placeholder}
        className="mt-1.5 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-2 text-[13px] text-ink outline-none placeholder:text-ink-faint focus:border-accent/60 focus:shadow-glow"
      />
      <p id={`${fieldId}-hint`} className="mt-1.5 text-[11.5px] text-ink-faint">
        Use at least {MIN_REASON_LENGTH} characters. This reason is saved with
        the grade for any appeal.
      </p>
      {disabledReason && !busy && (
        <p role="alert" className="mt-2 text-sm text-ink">
          {disabledReason}
        </p>
      )}
    </Dialog>
  );
}

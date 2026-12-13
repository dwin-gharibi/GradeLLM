"use client";

import { useState } from "react";

import { ConfirmDialog } from "@/components/ui/dialog";
import { useAction } from "@/lib/use-action";
import { runActions, type BulkResult } from "@/lib/actions";

const TYPE_TO_CONFIRM_ABOVE = 5;

export interface BulkAction {
  id: string;
  label: string;
  consequence: (count: number) => string;
  tone?: "primary" | "danger";
  params?: Record<string, unknown>;
}

export const RUN_BULK_ACTIONS: BulkAction[] = [
  {
    id: "requeue",
    label: "Requeue",
    consequence: (n) =>
      `Start ${n} fresh run${n === 1 ? "" : "s"}. Cached steps are replayed, so unchanged submissions cost little.`,
  },
  {
    id: "rejudge",
    label: "Re-judge",
    consequence: (n) =>
      `Ask the judge panel again for ${n} run${n === 1 ? "" : "s"}, keeping the measurements. This spends model budget.`,
  },
  {
    id: "release",
    label: "Release",
    tone: "danger",
    consequence: (n) =>
      `Publish ${n} held grade${n === 1 ? "" : "s"} without a human reading them. Learners see the marks immediately.`,
  },
  {
    id: "cancel",
    label: "Cancel",
    tone: "danger",
    consequence: (n) =>
      `Stop ${n} run${n === 1 ? "" : "s"} that are still going. Their submissions stay ungraded.`,
  },
];

export function BulkBar({
  selected,
  onClear,
  actions = RUN_BULK_ACTIONS,
  onDone,
}: {
  selected: string[];
  onClear: () => void;
  actions?: BulkAction[];
  onDone?: () => void;
}) {
  const [pending, setPending] = useState<BulkAction | null>(null);
  const [outcome, setOutcome] = useState<BulkResult | null>(null);
  const [reason, setReason] = useState("");
  const action = useAction<BulkResult>();

  if (selected.length === 0 && !outcome) return null;

  const failures = outcome?.results.filter((row) => !row.ok) ?? [];

  return (
    <>
      {selected.length > 0 && (
        <div className="sticky bottom-4 z-30 mx-auto flex w-fit max-w-full flex-wrap items-center gap-2 rounded-lg border border-line-strong bg-surface px-3 py-2 shadow-elevate-lg">
          <span className="text-[13px] font-medium text-ink">
            {selected.length} selected
          </span>
          <span aria-hidden className="h-4 w-px bg-line" />
          {actions.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setPending(item)}
              className={
                item.tone === "danger"
                  ? "rounded-md border border-bad/40 bg-bad-soft px-2.5 py-1 text-[12.5px] font-medium text-bad transition-colors hover:border-bad/70"
                  : "rounded-md border border-line bg-surface-muted px-2.5 py-1 text-[12.5px] font-medium text-ink transition-colors hover:border-line-strong"
              }
            >
              {item.label}
            </button>
          ))}
          <button
            type="button"
            onClick={onClear}
            className="ms-1 rounded-md px-2 py-1 text-[12.5px] text-ink-faint transition-colors hover:text-ink"
          >
            Clear
          </button>
        </div>
      )}

      <ConfirmDialog
        open={pending !== null}
        onClose={() => setPending(null)}
        busy={action.busy}
        tone={pending?.tone === "danger" ? "danger" : "primary"}
        title={`${pending?.label} ${selected.length} run${selected.length === 1 ? "" : "s"}`}
        confirmLabel={pending?.label}
        consequence={pending?.consequence(selected.length)}
        requireTyping={
          selected.length > TYPE_TO_CONFIRM_ABOVE ? pending?.id : undefined
        }
        onConfirm={async () => {
          if (!pending) return;
          const params: Record<string, unknown> = { ...pending.params };
          if (reason.trim()) params.reason = reason.trim();
          const result = await action.run(
            () => runActions.bulk(pending.id, selected, params),
            {
              success: `${pending.label} finished across ${selected.length} run${selected.length === 1 ? "" : "s"}.`,
              failure: `Could not ${pending.label.toLowerCase()} these runs`,
              revalidate: [
                (key: string) =>
                  key.startsWith("/runs") || key.startsWith("/review-queue"),
              ],
            },
          );
          setPending(null);
          if (result) {
            setOutcome(result);
            onClear();
            onDone?.();
          }
        }}
      >
        {(pending?.id === "release" || pending?.id === "cancel") && (
          <div className="mt-3">
            <label className="label block">
              Reason (recorded on every run)
            </label>
            <textarea
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={2}
              className="mt-1.5 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-1.5 text-[13px] text-ink outline-none focus:border-accent/60 focus:shadow-glow"
            />
          </div>
        )}
      </ConfirmDialog>

      <ConfirmDialog
        open={outcome !== null && failures.length > 0}
        onClose={() => setOutcome(null)}
        onConfirm={() => setOutcome(null)}
        title={`${failures.length} of ${outcome?.results.length} did not go through`}
        confirmLabel="Close"
        tone="danger"
        consequence="The rest were applied. These were refused, with the reason the server gave:"
      >
        <ul className="mt-1 max-h-64 space-y-1.5 overflow-y-auto">
          {failures.map((row) => (
            <li key={row.run_id} className="well px-2.5 py-2 text-[12px]">
              <span className="font-mono text-ink-muted">
                {row.run_id.slice(0, 8)}
              </span>
              <span className="ms-2 text-bad">{row.error ?? "refused"}</span>
            </li>
          ))}
        </ul>
      </ConfirmDialog>
    </>
  );
}

export function useSelection<T extends { id: string }>(rows: T[]) {
  const [selected, setSelected] = useState<string[]>([]);
  const visible = new Set(rows.map((row) => row.id));
  const live = selected.filter((id) => visible.has(id));

  return {
    selected: live,
    isSelected: (id: string) => live.includes(id),
    toggle: (id: string) =>
      setSelected((current) =>
        current.includes(id)
          ? current.filter((item) => item !== id)
          : [...current, id],
      ),
    toggleAll: () =>
      setSelected(live.length === rows.length ? [] : rows.map((row) => row.id)),
    allSelected: rows.length > 0 && live.length === rows.length,
    someSelected: live.length > 0 && live.length < rows.length,
    clear: () => setSelected([]),
  };
}

"use client";

import { SceneHeader } from "@/components/extension-header";
import useSWR from "swr";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import clsx from "clsx";

import {
  actionLink,
  filterStyle,
  Initials,
  SearchBox,
  useCohortAccess,
} from "@/components/cohort-controls";
import { useWorkspaceView } from "@/components/workspace-view";
import { triage, readOrder } from "./triage";
import { fetcher, type ReviewItem } from "@/lib/api";
import {
  Card,
  ConfidenceBar,
  Empty,
  ErrorNote,
  Loading,
  formatPoints,
  relativeTime,
} from "@/components/primitives";
import { BulkBar, useSelection } from "@/components/panels/bulk-bar";
import { Dialog } from "@/components/ui/dialog";
import { useShortcuts } from "@/components/ui/shortcuts";
import { useAction } from "@/lib/use-action";
import { runActions } from "@/lib/actions";

const RELEASE_ACTION = [
  {
    id: "release",
    label: "Release",
    tone: "danger" as const,
    consequence: (n: number) =>
      `Publish ${n} held grade${n === 1 ? "" : "s"} in one action. Learners can see their grades immediately. Each grade records the same release reason.`,
  },
];

export default function ReviewQueue() {
  const router = useRouter();
  const { data, error, isLoading, mutate } = useSWR<ReviewItem[]>(
    "/review-queue/",
    fetcher,
    { refreshInterval: 20_000 },
  );

  const { me, can } = useCohortAccess();
  const canRelease = can("run.override");
  const [focused, setFocused] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [rubric, setRubric] = useState("");
  const order = useWorkspaceView(me, "review.order", "confidence", readOrder);
  const [releasing, setReleasing] = useState<ReviewItem | null>(null);

  const rows = triage(data ?? [], query, rubric, order.value).map((item) => ({
    ...item,
    id: item.run_id,
  }));
  const selection = useSelection(rows);
  const cursor = Math.max(
    0,
    rows.findIndex((row) => row.id === focused),
  );
  const current = rows[cursor];
  const rubrics = [...new Set((data ?? []).map((row) => row.rubric))].sort();

  function move(delta: number) {
    if (document.querySelector('[role="dialog"]')) return;
    const row = rows[Math.max(0, Math.min(rows.length - 1, cursor + delta))];
    if (!row) return;
    setFocused(row.id);
    document.getElementById(`review-${row.id}`)?.focus({ preventScroll: true });
    document
      .getElementById(`item-${row.id}`)
      ?.scrollIntoView({ block: "nearest" });
  }

  useEffect(() => {
    const open = (event: KeyboardEvent) => {
      if (event.key !== "Enter" || event.target !== document.body || !current)
        return;
      if (event.defaultPrevented || document.querySelector('[role="dialog"]'))
        return;
      router.push(`/runs/${current.id}`);
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, [current, router]);

  useShortcuts([
    {
      keys: "j",
      label: "Next in the queue",
      group: "Review",
      run: () => move(1),
    },
    {
      keys: "k",
      label: "Previous in the queue",
      group: "Review",
      run: () => move(-1),
    },
    ...(canRelease
      ? [
          {
            keys: "r",
            label: "Release the current grade",
            group: "Review",
            run: () => {
              if (current && !document.querySelector('[role="dialog"]'))
                setReleasing(current);
            },
          },
          {
            keys: "x",
            label: "Select the current row",
            group: "Review",
            run: () => {
              if (current && !document.querySelector('[role="dialog"]'))
                selection.toggle(current.id);
            },
          },
        ]
      : []),
  ]);

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;

  return (
    <div className="space-y-5">
      <SceneHeader
        scene="review"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Review queue <span className="text-ink-faint">({data.length})</span>
          </h1>
          <p className="mt-1 text-[13px] text-ink-muted">
            Open a run to check its evidence before releasing a grade.
          </p>
        </div>
        <p className="hidden text-xs text-ink-muted sm:block">
          <kbd>J</kbd> / <kbd>K</kbd> move · <kbd>Enter</kbd> open
          {canRelease && (
            <>
              {" "}
              · <kbd>R</kbd> release
            </>
          )}
        </p>
      </SceneHeader>

      {data.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <SearchBox
            label="Search held grades"
            hint="Learner, rubric or reason"
            value={query}
            onChange={(value) => {
              setQuery(value);
              setFocused(null);
              selection.clear();
            }}
          />
          <select
            className={filterStyle + " sm:max-w-[15rem]"}
            value={rubric}
            aria-label="Filter by rubric"
            onChange={(event) => {
              setRubric(event.target.value);
              setFocused(null);
              selection.clear();
            }}
          >
            <option value="">All rubrics</option>
            {rubrics.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
          <select
            className={filterStyle}
            value={order.value}
            aria-label="Review order"
            onChange={(event) => {
              order.save(event.target.value);
              setFocused(null);
            }}
          >
            <option value="confidence">Lowest confidence</option>
            <option value="oldest">Oldest first</option>
            <option value="newest">Newest first</option>
            <option value="score">Lowest score</option>
          </select>
          {(query || rubric) && (
            <button
              type="button"
              className="p-2 text-sm text-accent hover:underline"
              onClick={() => {
                setQuery("");
                setRubric("");
                setFocused(null);
                selection.clear();
              }}
            >
              Clear filters
            </button>
          )}
        </div>
      )}

      <Card flush>
        {data.length === 0 ? (
          <div className="panel">
            <Empty>
              Nothing is waiting on you. Grades held for review will appear
              here.
            </Empty>
          </div>
        ) : (
          <div className="panel">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-line px-4 py-3 text-xs text-ink-muted">
              <span aria-live="polite">
                {rows.length} of {data.length} held grades
              </span>
              <span>
                {data.length === 200
                  ? "Showing the 200 grades with the lowest confidence"
                  : current && `Current grade ${cursor + 1} of ${rows.length}`}
              </span>
            </div>
            {!rows.length && (
              <Empty>
                No held grades match these filters. Try a different rubric or
                search term.
              </Empty>
            )}
            <ul className="divide-y divide-line">
              {rows.map((item, index) => (
                <li
                  key={item.id}
                  id={`item-${item.id}`}
                  onFocus={() => setFocused(item.id)}
                  className={clsx(
                    "flex scroll-m-20 items-start gap-3 border-s-[3px] p-3 transition-colors sm:p-4",
                    index === cursor
                      ? "border-accent bg-accent/[0.07]"
                      : "border-transparent",
                    selection.isSelected(item.id) && "bg-accent/[0.12]",
                  )}
                >
                  {canRelease && (
                    <input
                      type="checkbox"
                      aria-label={`Select ${item.learner}`}
                      checked={selection.isSelected(item.id)}
                      onChange={() => selection.toggle(item.id)}
                      className="mt-2 size-4 shrink-0 accent-[rgb(var(--accent))]"
                    />
                  )}
                  <div className="hidden sm:block">
                    <Initials name={item.learner} />
                  </div>
                  <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
                      <div className="min-w-0 flex-[1_1_12rem]">
                        <Link
                          id={`review-${item.id}`}
                          href={`/runs/${item.id}`}
                          className="text-[15px] font-semibold hover:text-accent hover:underline"
                        >
                          {item.learner}
                        </Link>
                        <p className="mt-0.5 text-xs text-ink-muted">
                          {item.rubric} · {relativeTime(item.created_at)}
                        </p>
                      </div>
                      <div>
                        <p className="label">Score</p>
                        <span className="text-sm font-semibold tabular-nums">
                          {formatPoints(item.points, item.max_points)}
                        </span>
                      </div>
                      <div className="w-32">
                        <p className="label mb-1">Confidence</p>
                        <ConfidenceBar value={item.confidence} />
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Link className={actionLink} href={`/runs/${item.id}`}>
                          Review run
                        </Link>
                        {canRelease && (
                          <button
                            type="button"
                            onClick={() => setReleasing(item)}
                            className="rounded-lg px-3 py-2 text-[13px] font-medium text-ink-muted hover:bg-surface-sunken"
                          >
                            Release
                          </button>
                        )}
                      </div>
                    </div>
                    {item.reasons.length > 0 && (
                      <ul className="mt-3 space-y-1 border-s-2 border-warn/60 ps-3 text-[13px] text-ink-muted">
                        {item.reasons.map((reason, i) => (
                          <li key={i}>{reason}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      <ReleaseDialog
        item={canRelease ? releasing : null}
        onClose={() => setReleasing(null)}
        onDone={() => mutate()}
      />

      <BulkBar
        selected={canRelease ? selection.selected : []}
        onClear={selection.clear}
        actions={RELEASE_ACTION}
        onDone={() => mutate()}
      />
    </div>
  );
}

function ReleaseDialog({
  item,
  onClose,
  onDone,
}: {
  item: ReviewItem | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [reason, setReason] = useState("");
  const action = useAction<unknown>();
  const tooShort = reason.trim().length < 12;

  useEffect(() => {
    if (item) setReason("");
  }, [item]);

  return (
    <Dialog
      open={item !== null}
      onClose={onClose}
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title={item ? `Release ${item.learner}'s grade` : "Release"}
      description={
        item
          ? `Publish ${formatPoints(item.points, item.max_points)} for ${item.rubric}. The learner can see the grade immediately.`
          : undefined
      }
      size="sm"
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={action.busy}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={action.busy || tooShort}
            onClick={async () => {
              if (!item) return;
              await action.run(
                () =>
                  runActions.release(item.run_id, { reason: reason.trim() }),
                {
                  success: `Released ${item.learner}'s grade.`,
                  failure: "Could not release this grade",
                  revalidate: [
                    (key: string) =>
                      key.startsWith("/review-queue") ||
                      key.startsWith("/runs"),
                  ],
                  undo: {
                    label: "Put it back",
                    run: () =>
                      runActions
                        .hold(item.run_id, {
                          reason: "Undone immediately after release.",
                        })
                        .then(onDone),
                  },
                  onDone: () => {
                    onClose();
                    onDone();
                  },
                },
              );
            }}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {action.busy ? "Releasing…" : "Release"}
          </button>
        </>
      }
    >
      {item && item.reasons.length > 0 && (
        <div className="well px-3 py-2.5">
          <p className="label pb-1">Why it was held</p>
          <ul className="space-y-0.5">
            {item.reasons.map((reason, index) => (
              <li
                key={index}
                className="text-[12.5px] leading-relaxed text-ink-muted"
              >
                {reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      <label htmlFor="release-reason" className="label mt-4 block">
        Why is it safe to release?
      </label>
      <textarea
        id="release-reason"
        aria-describedby="release-help"
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        rows={3}
        placeholder="Describe the evidence you checked."
        className="mt-1.5 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-2 text-[13px] text-ink outline-none placeholder:text-ink-faint focus:border-accent/60 focus:shadow-glow"
      />
      <p id="release-help" className="mt-1.5 text-xs text-ink-muted">
        {tooShort &&
          `Enter at least ${12 - reason.trim().length} more characters. `}
        The learner can see this reason if they appeal.
      </p>
    </Dialog>
  );
}

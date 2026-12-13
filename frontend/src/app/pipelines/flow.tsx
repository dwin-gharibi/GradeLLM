import clsx from "clsx";
import { useState } from "react";
import { Button } from "@/components/panels/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import type { Stage, Grader } from "@/lib/pipelines";

export type Selection = [stage: number, branch: number];
const colors = [
  "bg-accent",
  "bg-series-3",
  "bg-series-2",
  "bg-series-5",
  "bg-series-4",
];
const paths = {
  up: "M12 20V4m-7 7 7-7 7 7",
  down: "M12 4v16m-7-7 7 7 7-7",
  remove: "M5 6h14M9 6V3h6v3M7 6l1 15h8l1-15M10 10v7m4-7v7",
  plus: "M12 5v14M5 12h14",
  split: "M12 3v5M5 13V8h14v5M2 14h6v6H2zM16 14h6v6h-6z",
  sum: "M18 7V4H5l8 8-8 8h13v-3",
};
function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4 shrink-0"
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function Flow({
  stages,
  editable,
  position,
  select,
  change,
}: {
  stages: Stage[];
  editable: boolean;
  position: Selection;
  select: (position: Selection, inspect?: boolean) => void;
  change: (stages: Stage[]) => void;
}) {
  const [remove, setRemove] = useState<number | null>(null);
  const flat = stages.flatMap((stage) => stage.branches);
  const total = flat.reduce((sum, branch) => sum + branch.points, 0);
  function move(from: number, to: number) {
    const next = [...stages];
    [next[from], next[to]] = [next[to], next[from]];
    change(next);
    select([to, 0]);
  }
  function add(index: number) {
    const stage = stages[index];
    const branch: Grader = {
      title: `Grader ${flat.length + 1}`,
      points: 10,
      judge: "heuristic",
      criterion: "",
    };
    if (stage) {
      change(
        stages.map((s, i) =>
          i === index ? { ...stage, branches: [...stage.branches, branch] } : s,
        ),
      );
    } else {
      change([...stages, { title: `Review ${index + 1}`, branches: [branch] }]);
    }
    select([index, stage?.branches.length ?? 0], true);
  }
  return (
    <section
      aria-label="Grading flow"
      className="min-w-0 rounded-xl border border-line bg-surface-sunken px-3 py-4 sm:px-5"
      style={{
        backgroundImage:
          "radial-gradient(rgb(var(--line)) 1px, transparent 1px)",
        backgroundSize: "16px 16px",
      }}
    >
      <div className="flex justify-center">
        <span className="inline-flex items-center gap-2 rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium">
          <span className="h-2 w-2 rounded-full bg-ok" /> Submission evidence
        </span>
      </div>
      <ol>
        {stages.map((stage, i) => {
          const many = stage.branches.length > 1;
          const offset = stages
            .slice(0, i)
            .reduce((sum, s) => sum + s.branches.length, 0);
          return (
            <li key={i}>
              <div aria-hidden className="mx-auto h-5 w-px bg-line-strong" />
              <div
                className={clsx(
                  "rounded-xl border bg-surface p-3 shadow-elevate sm:p-4",
                  position[0] === i ? "border-accent/45" : "border-line-strong",
                )}
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-1 items-center gap-2">
                    <span
                      className={clsx(
                        "grid size-8 shrink-0 place-items-center rounded-lg text-xs font-semibold tabular-nums",
                        position[0] === i
                          ? "bg-accent text-white"
                          : "bg-surface-muted text-ink-muted",
                      )}
                    >
                      {String(i + 1).padStart(2, "0")}
                    </span>
                    <div className="min-w-0">
                      <h2
                        className="truncate text-sm font-semibold"
                        title={stage.title}
                      >
                        {stage.title || "Untitled stage"}
                      </h2>
                      <p className="flex items-center gap-1 text-xs text-ink-muted">
                        {many ? (
                          <>
                            <Icon name="split" />
                            {stage.branches.length} in parallel
                          </>
                        ) : (
                          "Single grader"
                        )}
                      </p>
                    </div>
                  </div>
                  {editable && (
                    <div className="flex items-center">
                      {(["up", "down", "remove"] as const).map((action) => {
                        const label =
                          action === "remove"
                            ? `Remove stage ${i + 1}`
                            : `Move stage ${i + 1} ${action}`;
                        return (
                          <button
                            type="button"
                            key={action}
                            className="grid h-8 w-8 place-items-center rounded-md text-ink-muted hover:bg-surface-muted hover:text-ink disabled:opacity-30"
                            aria-label={label}
                            title={label}
                            disabled={
                              action === "up"
                                ? i === 0
                                : action === "down"
                                  ? i === stages.length - 1
                                  : stages.length === 1
                            }
                            onClick={() =>
                              action === "remove"
                                ? setRemove(i)
                                : move(i, i + (action === "up" ? -1 : 1))
                            }
                          >
                            <Icon name={action} />
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
                <div className={clsx("grid gap-2", many && "sm:grid-cols-2")}>
                  {stage.branches.map((branch, j) => {
                    const active = i === position[0] && j === position[1];
                    return (
                      <button
                        type="button"
                        key={j}
                        aria-pressed={active}
                        aria-controls="grader-settings"
                        onClick={() => select([i, j], true)}
                        className={clsx(
                          "min-w-0 rounded-lg border p-3 text-left transition-colors",
                          active
                            ? "border-accent bg-accent-soft ring-1 ring-accent/50"
                            : "border-line bg-surface-sunken hover:border-line-strong hover:bg-surface-muted",
                        )}
                      >
                        <span className="flex items-center justify-between gap-2">
                          <span className="flex min-w-0 items-center gap-2 font-medium">
                            <span
                              aria-hidden
                              className={clsx(
                                "h-2 w-2 shrink-0 rounded-sm",
                                colors[(offset + j) % colors.length],
                              )}
                            />
                            <span className="truncate">
                              {branch.title || "Untitled grader"}
                            </span>
                          </span>
                          <span className="shrink-0 text-xs font-medium tabular-nums">
                            {branch.points} pts
                          </span>
                        </span>
                        <span className="mt-1 block truncate pl-4 text-xs text-ink-muted">
                          {branch.judge}
                          {!branch.criterion.trim() && (
                            <span className="text-warn">
                              {" "}
                              · Needs instructions
                            </span>
                          )}
                        </span>
                        <span
                          className="mt-2 block h-1 rounded-full bg-line"
                          aria-hidden
                        >
                          <span
                            className={clsx(
                              "block h-full rounded-full",
                              colors[(offset + j) % colors.length],
                            )}
                            style={{
                              width:
                                Math.max(
                                  0,
                                  Math.min(
                                    100,
                                    (branch.points / (total || 1)) * 100,
                                  ),
                                ) + "%",
                            }}
                          />
                        </span>
                      </button>
                    );
                  })}
                </div>
                {editable && stage.branches.length < 4 && (
                  <button
                    type="button"
                    className="mt-2 inline-flex min-h-7 items-center gap-1 rounded px-1 text-xs font-medium text-accent hover:bg-accent-soft"
                    aria-label={`Add grader to stage ${i + 1}`}
                    onClick={() => add(i)}
                  >
                    <Icon name="plus" />
                    Add grader
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      <div className="flex flex-col items-center">
        <div className="h-4 w-px bg-line-strong" />
        {editable && stages.length < 8 && (
          <>
            <Button onClick={() => add(stages.length)}>
              <Icon name="plus" />
              Add stage
            </Button>
            <div className="h-4 w-px bg-line-strong" />
          </>
        )}
      </div>
      <div className="rounded-lg border border-line-strong bg-surface p-4 shadow-elevate">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Icon name="sum" />
            Combined grade
          </h2>
          <span className="font-mono text-sm font-semibold">{total} pts</span>
        </div>
        <div
          aria-hidden
          className="my-3 flex h-2 gap-0.5 overflow-hidden rounded-full"
        >
          {flat.map((branch, i) => (
            <div
              key={i}
              className={colors[i % colors.length]}
              style={{ flex: Math.max(branch.points, 0) }}
            />
          ))}
        </div>
        <p className="text-xs text-ink-muted">
          Each grader contributes its earned points to the total.
        </p>
      </div>
      <ConfirmDialog
        open={remove !== null}
        title="Remove stage?"
        description="This removes the stage and all its graders from your draft."
        confirmLabel="Remove stage"
        tone="danger"
        onClose={() => setRemove(null)}
        onConfirm={() => {
          change(stages.filter((_, i) => i !== remove));
          select([0, 0]);
          setRemove(null);
        }}
      />
    </section>
  );
}

"use client";

import { SceneHeader } from "@/components/extension-header";
import { useState } from "react";
import useSWR, { mutate } from "swr";
import { Icon } from "@/components/icon";
import { useSettingsList } from "@/lib/use-settings-list";
import Link from "next/link";
import clsx from "clsx";

import { AssignmentEditor } from "@/components/panels/assignment-editor";
import { Button, TextInput } from "@/components/panels/form";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Me } from "@/lib/api";
import type { AssignmentRow, CohortAnalytics, RubricRow } from "@/lib/panels";

export default function AssignmentSettingsPage() {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const can = (key: string) =>
    (me?.permissions ?? me?.scopes ?? []).some(
      (value) => value === "*" || value === key,
    );
  const assignments = useSettingsList<AssignmentRow>("/assignments/");
  const rubrics = useSettingsList<RubricRow>("/rubrics/");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  if (assignments.error) return <ErrorNote error={assignments.error} />;
  if (assignments.isLoading || !assignments.data) return <Loading />;

  const active =
    assignments.data.results.find((row) => row.id === editing) ?? null;

  const shown = assignments.data.results.filter((row) =>
    [row.title, row.slug, row.description]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );

  function changed() {
    setEditing(null);
    setCreating(false);
    setQuery("");
    void mutate(
      (key) =>
        typeof key === "string" &&
        (key.startsWith("/assignments/") || key === "/stats/"),
    );
  }

  return (
    <div className="space-y-6 [overflow-wrap:anywhere]">
      <SceneHeader
        scene="files"
        className="flex flex-wrap items-start justify-between gap-4"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Assignments</h1>
          <p className="mt-1 text-sm text-ink-muted">
            <Link href="/settings" className="text-accent hover:underline">
              Settings
            </Link>{" "}
            · Set instructions for learners and choose how to grade their work.
          </p>
        </div>
        {can("rubric.write") && (
          <Button
            tone={creating ? "quiet" : "primary"}
            onClick={() => {
              setCreating((value) => !value);
              setEditing(null);
            }}
          >
            <Icon name={creating ? "close" : "plus"} size={15} />
            {creating ? "Close" : "New assignment"}
          </Button>
        )}
      </SceneHeader>

      {rubrics.error && <ErrorNote error={rubrics.error} />}
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-52">
          <TextInput
            type="search"
            aria-label="Search assignments"
            placeholder="Find by title, slug or description"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <span className="text-xs text-ink-muted">
          {shown.length} of {assignments.data.count} assignments
        </span>
      </div>
      <div id="assignment-form" className="scroll-mt-6 empty:hidden">
        {creating && (
          <AssignmentEditor
            assignment={null}
            rubrics={rubrics.data?.results ?? []}
            onChanged={changed}
            onCancel={() => setCreating(false)}
          />
        )}

        {active && (
          <AssignmentEditor
            key={active.id}
            assignment={active}
            rubrics={rubrics.data?.results ?? []}
            onChanged={changed}
            onCancel={() => setEditing(null)}
          />
        )}
      </div>

      {shown.length === 0 ? (
        <Card>
          <Empty>
            {query ? "No matching assignments." : "No assignments yet."}
          </Empty>
        </Card>
      ) : (
        <div className="space-y-4">
          {shown.map((assignment) => (
            <AssignmentRowCard
              key={assignment.id}
              assignment={assignment}
              editable={can("rubric.write")}
              canReadAnalytics={can("analytics.read")}
              rubrics={rubrics.data?.results ?? []}
              editing={editing === assignment.id}
              onEdit={() => {
                setEditing(assignment.id);
                requestAnimationFrame(() =>
                  document
                    .getElementById("assignment-form")
                    ?.scrollIntoView({ block: "start" }),
                );
                setCreating(false);
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function AssignmentRowCard({
  assignment,
  rubrics,
  editing,
  editable,
  canReadAnalytics,
  onEdit,
}: {
  assignment: AssignmentRow;
  rubrics: RubricRow[];
  editing: boolean;
  editable: boolean;
  canReadAnalytics: boolean;
  onEdit: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const analytics = useSWR<CohortAnalytics>(
    expanded && canReadAnalytics
      ? `/analytics/?assignment=${assignment.id}`
      : null,
    fetcher,
  );
  const rubric = rubrics.find((row) => row.id === assignment.default_rubric);

  return (
    <Card
      title={assignment.title}
      subtitle={
        <>
          <code className="font-mono">{assignment.slug}</code>
          {rubric && ` · marked by ${rubric.slug}@${rubric.version}`}
          {assignment.due_at &&
            ` · due ${new Date(assignment.due_at).toLocaleString()}`}
          {assignment.late_penalty_per_day > 0 &&
            ` · ${(assignment.late_penalty_per_day * 100).toFixed(0)}% a day late`}
        </>
      }
      action={
        editable && (
          <button
            type="button"
            onClick={onEdit}
            className={clsx(
              "text-xs hover:underline",
              editing ? "text-ink" : "text-accent",
            )}
          >
            <Icon name="edit" className="me-1 inline" size={15} />
            {editing ? "Editing above" : "Edit"}
          </button>
        )
      }
    >
      {assignment.description && (
        <p className="text-sm text-ink-muted">{assignment.description}</p>
      )}
      {canReadAnalytics && (
        <button
          type="button"
          aria-expanded={expanded}
          className="me-4 mt-3 text-xs font-medium text-accent hover:underline"
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Hide results" : "View results"}
        </button>
      )}
      {expanded && analytics.error && <ErrorNote error={analytics.error} />}
      {expanded && analytics.isLoading && <Loading />}
      {expanded && analytics.data && (
        <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-4">
          {[
            ["Submissions", String(analytics.data.submissions)],
            ["Graded", String(analytics.data.graded)],
            [
              "Mean",
              analytics.data.mean_percentage === null
                ? "—"
                : `${analytics.data.mean_percentage.toFixed(1)}%`,
            ],
            [
              "Pass rate",
              analytics.data.pass_rate === null
                ? "—"
                : `${(analytics.data.pass_rate * 100).toFixed(0)}%`,
            ],
          ].map(([label, value]) => (
            <div key={label}>
              <dt className="label">{label}</dt>
              <dd className="mt-0.5 text-sm tabular-nums text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <Link
        href={`/assignments/${assignment.id}`}
        prefetch={false}
        className="mt-3 inline-block text-xs text-accent hover:underline"
      >
        Open the cohort view
      </Link>
    </Card>
  );
}

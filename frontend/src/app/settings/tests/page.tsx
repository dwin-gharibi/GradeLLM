"use client";
import { ExtensionHeader } from "@/components/extension-header";

import { useState } from "react";
import {
  Ban,
  Braces,
  Clock3,
  FileCode2,
  FileSearch,
  ListChecks,
  Pause,
  PencilLine,
  Plus,
  Search,
  ShieldAlert,
  Target,
  Terminal,
  TestTubeDiagonal,
} from "lucide-react";
import Link from "next/link";
import useSWR from "swr";
import { SuiteEditor } from "@/components/panels/suite-editor";

import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import {
  api,
  fetcher,
  type Assignment,
  type Me,
  type TestCatalogue,
  type TestPlan,
  type TestSuite,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";

const REVALIDATE = [(key: string) => key.startsWith("/test-suites/")];

export default function TestsPage() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const can = (key: string) =>
    permissions.includes("*") || permissions.includes(key);
  const canRead = can("rubric.read");
  const canEdit = can("rubric.write");
  const suites = useSettingsList<TestSuite>(canRead ? "/test-suites/" : null);
  const catalogue = useSWR<TestCatalogue>(
    canRead ? "/test-catalogue/" : null,
    fetcher,
  );
  const assignments = useSettingsList<Assignment>(
    canRead ? "/assignments/" : null,
  );
  const [query, search] = useState("");
  const [filter, setFilter] = useState("all");

  const [editing, setEditing] = useState<Partial<TestSuite> | null>(null);
  const [planning, setPlanning] = useState<TestSuite | null>(null);

  if (me.error) return <ErrorNote error={me.error} />;
  if (me.data && !canRead)
    return (
      <Empty>
        Ask the workspace administrator for rubric access to view test suites.
      </Empty>
    );
  if (suites.error || catalogue.error)
    return <ErrorNote error={suites.error ?? catalogue.error} />;
  if (!suites.data || !catalogue.data) return <Loading />;

  const rows = suites.data.results;
  const titles = new Map(
    assignments.data?.results.map((assignment) => [
      assignment.id,
      assignment.title,
    ]),
  );
  const runtimes = new Map(
    catalogue.data.runtimes.map((runtime) => [runtime.name, runtime.label]),
  );
  const term = query.trim().toLowerCase();
  const matching = rows.filter((suite) => {
    if (filter === "active" && !suite.is_active) return false;
    if (filter === "paused" && suite.is_active) return false;
    if (
      filter === "blocking" &&
      !suite.cases.some((item) => item.is_active && item.is_blocking)
    )
      return false;
    if (filter === "empty" && suite.cases.some((item) => item.is_active))
      return false;
    if (
      filter === "unscored" &&
      suite.criterion_key &&
      suite.total_points > 0 &&
      suite.weight > 0
    )
      return false;
    return (
      !term ||
      [
        suite.title,
        suite.slug,
        suite.description,
        suite.criterion_key,
        suite.runtime,
        titles.get(suite.assignment ?? ""),
        suite.rubric,
        ...suite.cases.flatMap((item) => [item.key, item.title]),
      ]
        .join(" ")
        .toLowerCase()
        .includes(term)
    );
  });
  function reset() {
    search("");
    setFilter("all");
  }

  return (
    <div className="space-y-6">
      <ExtensionHeader
        scene="checklist"
        title="Tests"
        actions={
          <>
            {canEdit && (
              <Button tone="primary" onClick={() => setEditing({ cases: [] })}>
                <Plus size={16} aria-hidden /> Define a suite
              </Button>
            )}
            <Link href="/settings" className="ms-2 text-accent hover:underline">
              Settings
            </Link>
          </>
        }
      >
        Define checks for submitted code and preview the sandbox commands. Open
        a grading run to see the actual results.
      </ExtensionHeader>

      <Card
        title={`${suites.data.count} suite${suites.data.count === 1 ? "" : "s"}`}
        subtitle="Suite points come from active cases. The rubric determines how those results count toward the grade."
      >
        {assignments.error && (
          <ErrorNote
            error={assignments.error}
            onRetry={() => void assignments.mutate()}
          />
        )}
        {rows.length === 0 ? (
          <Empty>
            {canEdit
              ? "Define a suite to check an assignment requirement. Start with one test case and its expected result."
              : "No test suites have been defined in this workspace."}
          </Empty>
        ) : (
          <>
            <div className="mb-1 grid min-w-0 gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,13rem)_auto]">
              <div className="relative min-w-0">
                <Search
                  size={16}
                  aria-hidden
                  className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
                />
                <TextInput
                  className="ps-9"
                  aria-label="Find test suites"
                  type="search"
                  placeholder="Find a suite, assignment, criterion or case"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
              </div>
              <SelectInput
                aria-label="Filter test suites"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="all">All suites</option>
                <option value="active">Active</option>
                <option value="paused">Paused</option>
                <option value="blocking">With blocking cases</option>
                <option value="empty">No active cases</option>
                <option value="unscored">Evidence only</option>
              </SelectInput>
              {(query || filter !== "all") && (
                <Button onClick={reset}>Clear filters</Button>
              )}
            </div>
            {!matching.length && (
              <Empty>
                No matching suites. Try another case name or clear the filters.
              </Empty>
            )}
            <ul aria-label="Test suites" className="divide-y divide-line">
              {matching.map((suite) => (
                <SuiteRow
                  key={suite.id}
                  suite={suite}
                  assignment={titles.get(suite.assignment ?? "")}
                  runtime={runtimes.get(suite.runtime) ?? suite.runtime}
                  canEdit={canEdit}
                  onEdit={() => setEditing(suite)}
                  onPlan={() => setPlanning(suite)}
                />
              ))}
            </ul>
          </>
        )}
      </Card>

      {editing && canEdit && (
        <SuiteEditor
          initial={editing}
          catalogue={catalogue.data}
          assignments={assignments.data?.results ?? []}
          onSaved={reset}
          onClose={() => setEditing(null)}
        />
      )}

      {planning && (
        <PlanDialog suite={planning} onClose={() => setPlanning(null)} />
      )}
    </div>
  );
}

function SuiteRow({
  suite,
  assignment,
  runtime,
  canEdit,
  onEdit,
  onPlan,
}: {
  suite: TestSuite;
  assignment?: string;
  runtime: string;
  canEdit: boolean;
  onEdit: () => void;
  onPlan: () => void;
}) {
  const action = useAction<void>();
  const [confirming, setConfirming] = useState(false);
  const enabled = suite.cases.filter((one) => one.is_active);
  const blocking = enabled.filter((one) => one.is_blocking).length;
  const scored =
    !!suite.criterion_key && suite.total_points > 0 && suite.weight > 0;
  const Glyph = !suite.is_active
    ? Pause
    : !enabled.length
      ? Ban
      : suite.runtime === "shell"
        ? Terminal
        : suite.runtime === "node"
          ? Braces
          : FileCode2;
  const points = Number(suite.total_points.toFixed(4));
  return (
    <li className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3 gap-y-3 py-5 last:pb-0 lg:grid-cols-[auto_minmax(0,1fr)_auto_auto] lg:gap-x-5 [overflow-wrap:anywhere]">
      <span
        aria-hidden
        className={
          suite.is_active && enabled.length
            ? "grid size-10 place-items-center rounded-lg bg-accent-soft text-accent"
            : "grid size-10 place-items-center rounded-lg bg-surface-muted text-ink-muted"
        }
      >
        <Glyph size={20} />
      </span>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <h3 className="text-base font-semibold leading-snug text-ink">
            {suite.title}
          </h3>
          {!suite.is_active && (
            <span className="delta bg-surface-muted text-ink-muted">
              Paused
            </span>
          )}
          {!enabled.length && (
            <span className="delta bg-warn-soft text-warn">
              No active cases
            </span>
          )}
          {blocking > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md bg-warn-soft px-2 py-1 text-xs font-medium text-warn">
              <ShieldAlert size={14} aria-hidden /> {blocking} blocking
            </span>
          )}
        </div>
        <p className="mt-1 text-[13px] leading-relaxed text-ink-muted">
          {suite.assignment &&
            (assignment || "Assignment " + suite.assignment.slice(0, 8))}
          {suite.assignment && suite.rubric && " · "}
          {suite.rubric && (
            <>
              Rubric <code>{suite.rubric.slice(0, 8)}</code>
            </>
          )}
        </p>
        {suite.description && (
          <p className="mt-1 text-[13px] leading-relaxed text-ink-muted">
            {suite.description}
          </p>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
          <span className="inline-flex items-center gap-1.5">
            <ListChecks
              size={16}
              aria-hidden
              className="shrink-0 text-ink-muted"
            />
            {enabled.length === suite.case_count
              ? enabled.length + (enabled.length === 1 ? " case" : " cases")
              : enabled.length + " of " + suite.case_count + " cases active"}
          </span>
          <span className="inline-flex min-w-0 items-center gap-1.5">
            <Target size={15} aria-hidden className="shrink-0 text-ink-muted" />
            <span>
              {suite.criterion_key && (
                <>
                  Criterion <code>{suite.criterion_key}</code>
                  {!scored && " · "}
                </>
              )}
              {!scored && "Evidence only"}
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5 text-ink-muted">
            <Clock3 size={14} aria-hidden /> {suite.timeout_s}s limit
          </span>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-ink-muted">
          {runtime} · <code>{suite.slug}</code>
          {suite.working_directory && (
            <>
              {" "}
              · <code>{suite.working_directory}</code>
            </>
          )}
          {suite.stop_on_failure && " · Stops on first failure"}
        </p>
      </div>
      <div className="col-span-2 flex flex-wrap items-baseline gap-1.5 text-[13px] text-ink-muted lg:col-span-1 lg:block lg:text-end">
        <span className="text-xl font-semibold leading-tight tabular-nums text-ink lg:block">
          {points}
        </span>
        {points === 1 ? "point" : "points"}
      </div>
      <div className="col-span-2 flex flex-wrap items-center gap-2 lg:col-span-1">
        <Button onClick={onPlan} aria-label={"View plan for " + suite.title}>
          <FileSearch size={15} aria-hidden /> View plan
        </Button>
        {canEdit && (
          <>
            <Button
              aria-label={"Edit " + suite.title}
              title="Edit suite"
              onClick={onEdit}
            >
              <PencilLine size={15} aria-hidden />
            </Button>
            <Menu
              label={`Actions for ${suite.title}`}
              items={[
                { id: "edit", label: "Edit", run: onEdit },
                { id: "plan", label: "Show what will run", run: onPlan },
                {
                  id: "toggle",
                  disabled: action.busy,
                  label: suite.is_active ? "Pause" : "Resume",
                  hint: suite.is_active
                    ? "Pause the suite and keep its test cases."
                    : "Resume testing with the next submission.",
                  run: () => {
                    void action.run(
                      () =>
                        api
                          .updateTestSuite(suite.id, {
                            is_active: !suite.is_active,
                          })
                          .then(() => undefined),
                      {
                        success: suite.is_active ? "Paused." : "Resumed.",
                        failure: "Could not update the test suite",
                        revalidate: REVALIDATE,
                      },
                    );
                  },
                },
                {
                  id: "delete",
                  label: "Delete",
                  tone: "danger",
                  run: () => setConfirming(true),
                },
              ]}
            />
          </>
        )}
      </div>
      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title={`Delete ${suite.title}?`}
        description="Completed runs keep their test evidence. Future runs will skip this suite."
        confirmLabel="Delete"
        tone="danger"
        busy={action.busy}
        onConfirm={async () => {
          await action.run(() => api.deleteTestSuite(suite.id), {
            success: "Deleted.",
            failure: "Could not delete the test suite",
            revalidate: REVALIDATE,
          });
          setConfirming(false);
        }}
      />
    </li>
  );
}

function PlanDialog({
  suite,
  onClose,
}: {
  suite: TestSuite;
  onClose: () => void;
}) {
  const plan = useSWR<TestPlan>(`/test-suites/${suite.id}/plan/`, fetcher);

  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title={`What ${suite.title} runs`}
      description={
        suite.is_active
          ? "Preview the active cases in execution order. Opening this plan runs no commands."
          : "This suite is paused. Resume it to include these checks in future runs."
      }
    >
      {plan.error ? (
        <ErrorNote error={plan.error} />
      ) : !plan.data ? (
        <Loading />
      ) : (
        <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[13px] text-ink-muted">
            <span className="inline-flex items-center gap-1.5 font-medium text-ink">
              <TestTubeDiagonal size={16} aria-hidden />{" "}
              {plan.data.commands.length} active
            </span>
            <span>
              {Number(plan.data.total_points.toFixed(4))}{" "}
              {plan.data.total_points === 1 ? "point" : "points"}
            </span>
            <span>{plan.data.runtime}</span>
            {plan.data.stops_on_failure && (
              <span className="text-warn">Stops on first failure</span>
            )}
          </div>
          {plan.data.setup && (
            <div className="well px-3 py-2.5">
              <p className="label pb-1">Setup</p>
              <p className="whitespace-pre-wrap font-mono text-xs">
                {plan.data.setup}
              </p>
            </div>
          )}
          {!plan.data.commands.length && (
            <Empty>
              No active cases. Enable a case in the suite editor to include it
              in the plan.
            </Empty>
          )}
          <ol className="divide-y divide-line">
            {plan.data.commands.map((command, index) => (
              <li key={command.key} className="py-4 first:pt-0 last:pb-0">
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  <span className="text-xs text-ink-muted">{index + 1}.</span>
                  {command.label}
                  <span className="ms-auto text-xs text-ink-muted">
                    {command.points} pt
                  </span>
                  {command.blocking && (
                    <span className="delta bg-bad-soft text-bad">blocking</span>
                  )}
                </p>
                <p className="mt-2 whitespace-pre-wrap rounded-md bg-surface-muted px-3 py-2.5 font-mono text-xs leading-relaxed">
                  {command.command}
                </p>
                <p className="mt-2 flex flex-wrap items-start gap-x-2 gap-y-1 text-[13px] text-ink-muted">
                  <span>{command.expectation}</span>
                  <code className="min-w-0 whitespace-pre-wrap text-ink">
                    {command.expected}
                  </code>
                  <span className="ms-auto inline-flex items-center gap-1 text-xs">
                    <Clock3 size={13} aria-hidden /> {command.timeout_s}s limit
                  </span>
                </p>
              </li>
            ))}
          </ol>
          {plan.data.inactive_cases.length > 0 && (
            <p className="text-[11.5px] text-ink-faint">
              Inactive cases · {plan.data.inactive_cases.join(", ")}
            </p>
          )}
        </div>
      )}
    </Dialog>
  );
}

"use client";

import { SceneHeader } from "@/components/extension-header";
import { SceneExplorer, type SceneChoice } from "@/components/scene-explorer";
import { Suspense, useState, useRef, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import {
  filterStyle,
  Initials,
  Pager,
  SearchBox,
  useCohortAccess,
  useSearchTerm,
} from "@/components/cohort-controls";
import useSWR from "swr";
import Link from "next/link";
import { TransferLink } from "../exports/transfer-link";
import {
  ArrowLeft,
  BookOpen,
  CalendarDays,
  ChevronRight,
  CloudDownload,
  Paperclip,
  Plus,
  UserRound,
  X,
  ListChecks,
  SlidersHorizontal,
} from "lucide-react";
import { Files } from "./files";
import { canGradeCollected, sourceTitle } from "../grade/collected";

import { RunHistory } from "@/components/panels/submission";
import { activeRun } from "@/components/panels/inspector-runs";
import { RunActions } from "@/components/panels/run-actions";
import { Button, FormErrors, useWrite } from "@/components/panels/form";
import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  StatusPill,
} from "@/components/primitives";
import { fetcher, type Paginated, type Run, type RunStatus } from "@/lib/api";
import {
  RUNNING_STATUSES,
  write,
  type LearnerRow,
  formatBytes,
  type AssignmentRow,
  type RubricRow,
  type SubmissionRow,
} from "@/lib/panels";

const SubmitForm = dynamic(
  () => import("@/components/panels/submit-form").then((mod) => mod.SubmitForm),
  { loading: () => <Loading label="Opening the submission form" /> },
);

const STATUSES: RunStatus[] = [
  "completed",
  "needs_review",
  "pending",
  "detecting",
  "running",
  "aggregating",
  "failed",
  "cancelled",
];

const SOURCES = [
  "upload",
  "api",
  "canvas",
  "figma",
  "github",
  "gitlab",
  "google_classroom",
  "google_drive",
  "juniora",
  "moodle",
  "quera",
  "s3",
  "telegram",
  "url",
];

type ListedSubmission = SubmissionRow & { latest_status?: RunStatus | null };

function pollRuns(data?: Paginated<Run>) {
  return data?.results.some(activeRun) ? 4000 : 0;
}

export default function SubmissionsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ScopedSubmissions />
    </Suspense>
  );
}

function ScopedSubmissions() {
  const params = useSearchParams();
  return <Submissions key={params.toString()} />;
}

function Submissions() {
  const router = useRouter();
  const params = useSearchParams();
  const { can, me } = useCohortAccess();
  const canSubmit = can("submission.write");
  const canListAssignments = canSubmit || can("rubric.read");
  const canGrade = canGradeCollected(can);
  const [receipt, setReceipt] = useState("");
  const assignments = useSWR<Paginated<AssignmentRow>>(
    canListAssignments ? "/assignments/?page_size=200" : null,
    fetcher,
  );
  const rubrics = useSWR<Paginated<RubricRow>>(
    can("rubric.read") ? "/rubrics/?page_size=200" : null,
    fetcher,
  );

  const [assignment, setAssignment] = useState(params.get("assignment") ?? "");
  const [source, setSource] = useState(params.get("source") ?? "");
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);

  const [showFilters, toggleFilters] = useState(Boolean(source || status));
  const [addingTo, setAddingTo] = useState<string | null>(null);
  const adding = addingTo !== null;

  const term = useSearchTerm(query);
  const learnerId = params.get("learner");
  const submissionId = params.get("id");
  const learner = useSWR<LearnerRow>(
    learnerId && can("submission.read")
      ? `/learners/${encodeURIComponent(learnerId)}/`
      : null,
    fetcher,
  );
  const filters = new URLSearchParams({ page: String(page) });
  if (assignment) filters.set("assignment", assignment);
  if (source) filters.set("source", source);
  if (status && can("run.read")) filters.set("latest_status", status);
  if (term) filters.set("search", term);
  if (learnerId) filters.set("learner", learnerId);
  if (submissionId) filters.set("id", submissionId);

  const list = useSWR<Paginated<ListedSubmission>>(
    me ? `/submissions/?${filters}` : null,
    fetcher,
    {
      refreshInterval: (data) =>
        !selected &&
        !submissionId &&
        data?.results.some((row) =>
          RUNNING_STATUSES.some((status) => status === row.latest_status),
        )
          ? 5000
          : 0,
    },
  );
  const searching = query.trim() !== term;
  const rows = searching || list.error ? [] : (list.data?.results ?? []);
  const scopedOne =
    (submissionId || learnerId) &&
    list.data?.count === 1 &&
    !query &&
    !status &&
    !source &&
    !assignment;
  const active =
    rows.find((row) => row.id === selected) ??
    (scopedOne ? rows[0] : undefined);
  const firstPage = assignments.data?.results ?? [];
  const targetId = addingTo ?? active?.assignment ?? assignment;
  const resolveTarget =
    canListAssignments &&
    /^[a-f\d-]{32,36}$/i.test(targetId) &&
    !firstPage.some((row) => row.id === targetId);
  const linked = useSWR<AssignmentRow>(
    resolveTarget ? `/assignments/${targetId}/` : null,
    fetcher,
  );
  const options =
    resolveTarget && linked.data?.id === targetId
      ? [linked.data, ...firstPage]
      : firstPage;
  const titles = new Map(options.map((row) => [row.id, row.title]));
  const filtered = Boolean(
    query || assignment || source || status || learnerId || submissionId,
  );
  function clearFilters() {
    setQuery("");
    setSource("");
    setStatus("");
    setAssignment("");
    setPage(1);
    setSelected(null);
    if (params.toString()) router.replace("/submissions", { scroll: false });
  }

  if (active && !adding)
    return (
      <SubmissionDetail
        key={active.id}
        submission={active}
        assignment={titles.get(active.assignment)}
        rubrics={rubrics.data?.results ?? []}
        refresh={() => list.mutate()}
        close={() => {
          if (scopedOne) {
            router.replace("/submissions");
            return;
          }
          setSelected(null);
          void list.mutate();
          requestAnimationFrame(() =>
            document.getElementById("submission-" + active.id)?.focus(),
          );
        }}
      />
    );
  return (
    <div className="space-y-5">
      <SceneHeader
        scene="input"
        className="flex flex-wrap items-start justify-between gap-4"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Submissions</h1>
          <p className="mt-1 text-sm text-ink-muted">
            {learner.data?.display_name ||
              (list.data
                ? list.data.count.toLocaleString() +
                  " " +
                  (list.data.count === 1 ? "submission" : "submissions")
                : "Browse submitted work")}{" "}
            {learnerId && (
              <Link href="/submissions" className="ms-2 text-accent">
                Show all submissions
              </Link>
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <TransferLink dataset="submissions" />
          {can("integration.manage") && (
            <Link
              href="/integrations?view=catalog&task=import"
              className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line bg-surface px-3 text-[13px] font-medium hover:border-accent"
            >
              <CloudDownload size={16} aria-hidden /> Import from a service
            </Link>
          )}
          {canSubmit && (
            <Button
              tone={adding ? "quiet" : "primary"}
              onClick={() => {
                setReceipt("");
                setAddingTo(adding ? null : assignment);
              }}
            >
              {adding ? (
                <X aria-hidden size={16} />
              ) : (
                <Plus aria-hidden size={16} />
              )}
              {adding ? "Close" : "Add a submission"}
            </Button>
          )}
        </div>
      </SceneHeader>

      {receipt && (
        <p role="status" className="text-sm text-ok">
          {receipt}
        </p>
      )}

      {canSubmit && adding && (
        <SubmitForm
          assignments={options}
          initialAssignmentId={addingTo}
          nextAssignmentPage={assignments.data?.next}
          loadingAssignments={assignments.isLoading || linked.isLoading}
          assignmentError={assignments.error || (resolveTarget && linked.error)}
          rubrics={rubrics.data?.results ?? []}
          canGrade={can("run.execute")}
          canChooseLearner={can("submission.read")}
          onSubmitted={(message) => {
            setReceipt(message);
            setAddingTo(null);
            list.mutate();
          }}
        />
      )}

      <div className="flex flex-wrap items-center gap-2">
        <SearchBox
          label="Filter submissions"
          hint="Learner, assignment, reference or file"
          value={query}
          onChange={(value) => {
            setQuery(value);
            setPage(1);
          }}
        />
        <select
          aria-label="Assignment"
          value={assignment}
          onChange={(event) => {
            setAssignment(event.target.value);
            setPage(1);
          }}
          className={filterStyle + " sm:max-w-[15rem]"}
        >
          <option value="">All assignments</option>
          {assignment && !titles.has(assignment) && (
            <option value={assignment}>Linked assignment</option>
          )}
          {options.map((option) => (
            <option key={option.id} value={option.id}>
              {option.title}
            </option>
          ))}
        </select>
        <Button
          aria-expanded={showFilters}
          aria-controls="more-filters"
          onClick={() => toggleFilters(!showFilters)}
          className="min-h-10"
        >
          <SlidersHorizontal aria-hidden size={16} />
          Filters
          {(source || status) &&
            " (" + (Number(!!source) + Number(!!status)) + ")"}
        </Button>
        <div id="more-filters" hidden={!showFilters} className="basis-full">
          <div className="flex flex-wrap gap-2 pt-1">
            <select
              aria-label="Source"
              value={source}
              onChange={(event) => {
                setSource(event.target.value);
                setPage(1);
              }}
              className={filterStyle}
            >
              <option value="">Any source</option>
              {source && !SOURCES.includes(source) && (
                <option value={source}>{sourceTitle(source)}</option>
              )}
              {SOURCES.map((value) => (
                <option key={value} value={value}>
                  {sourceTitle(value)}
                </option>
              ))}
            </select>
            {can("run.read") && (
              <select
                aria-label="Run status"
                value={status}
                onChange={(event) => {
                  setStatus(event.target.value);
                  setPage(1);
                }}
                className={filterStyle}
              >
                <option value="">All run statuses</option>
                <option value="ungraded">No runs yet</option>
                {STATUSES.map((value) => (
                  <option key={value} value={value}>
                    {value.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>
        {filtered && (
          <button
            type="button"
            className="p-2 text-sm text-accent hover:underline"
            onClick={clearFilters}
          >
            Clear filters
          </button>
        )}
      </div>

      {searching ? (
        <Loading label="Filtering submissions" />
      ) : list.error ? (
        <ErrorNote error={list.error} onRetry={() => void list.mutate()} />
      ) : !list.data ? (
        <Loading label="Loading submissions" />
      ) : !rows.length ? (
        <Card>
          <Empty>
            {filtered
              ? "No submissions match. Clear the filters or try another search."
              : canSubmit
                ? "No submissions yet. Select Add a submission to enter the first attempt."
                : "No submissions are available to you yet."}
          </Empty>
        </Card>
      ) : (
        <section aria-label="Submitted work" className="panel overflow-hidden">
          <table className="w-full table-fixed text-start text-[13px]">
            <thead className="text-xs text-ink-muted">
              <tr className="border-b border-line [&>th]:px-4 [&>th]:py-3 [&>th]:text-start">
                <th scope="col">Learner</th>
                <th scope="col" className="hidden md:table-cell">
                  Assignment
                </th>
                <th scope="col" className="hidden w-24 xl:table-cell">
                  Files
                </th>
                <th scope="col" className="hidden w-36 sm:table-cell">
                  Submitted
                </th>
                <th scope="col" className="w-32 sm:w-40">
                  {can("run.read") ? "Status" : "Attempt"}
                </th>
                {canGrade && (
                  <th scope="col" className="hidden w-28 sm:table-cell">
                    Grading
                  </th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((row) => {
                const name = row.learner?.display_name || "Anonymous";
                const title =
                  titles.get(row.assignment) || row.external_ref || row.source;
                const date = new Date(row.submitted_at || row.created_at);
                return (
                  <tr
                    key={row.id}
                    className="group cursor-pointer [&>td]:px-4 [&>td]:py-3"
                    onClick={() => {
                      setSelected(row.id);
                      window.scrollTo(0, 0);
                    }}
                  >
                    <td>
                      <button
                        id={"submission-" + row.id}
                        type="button"
                        className="flex w-full items-center gap-3 rounded text-start"
                      >
                        <span className="sr-only">Read submission from </span>
                        <span className="hidden sm:block">
                          <Initials name={name} />
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-medium group-hover:text-accent">
                            {name}
                          </span>
                          <span className="sr-only"> for </span>
                          <span className="block truncate text-xs text-ink-muted md:sr-only">
                            {title}
                          </span>
                          <span className="sr-only">
                            , attempt {row.attempt}
                          </span>
                          <span className="mt-0.5 block text-xs text-ink-faint sm:hidden">
                            {date.toLocaleDateString(undefined, {
                              month: "short",
                              day: "numeric",
                            })}
                          </span>
                        </span>
                      </button>
                    </td>
                    <td className="hidden md:table-cell">
                      <span
                        className="block truncate font-medium"
                        title={title}
                      >
                        {title}
                      </span>
                      <span className="text-xs text-ink-muted">
                        {sourceTitle(row.source)} · Attempt {row.attempt}
                        {row.is_late ? " · Late" : ""}
                      </span>
                    </td>
                    <td className="hidden text-ink-muted xl:table-cell">
                      <div className="flex items-center gap-1.5">
                        <Paperclip aria-hidden size={14} />
                        {row.asset_count}
                      </div>
                    </td>
                    <td className="hidden sm:table-cell">
                      <time
                        dateTime={date.toISOString()}
                        title={date.toLocaleString()}
                      >
                        {date.toLocaleDateString(undefined, {
                          month: "short",
                          day: "numeric",
                          year: "numeric",
                        })}
                      </time>
                    </td>
                    <td>
                      <div className="flex items-center justify-between gap-1">
                        {row.latest_status ? (
                          <StatusPill status={row.latest_status} />
                        ) : (
                          <span className="text-xs text-ink-muted">
                            {can("run.read")
                              ? "Ungraded"
                              : "Attempt " + row.attempt}
                          </span>
                        )}
                        <ChevronRight
                          size={16}
                          className="shrink-0 text-ink-faint rtl:rotate-180"
                          aria-hidden
                        />
                      </div>
                    </td>
                    {canGrade && (
                      <td className="hidden sm:table-cell">
                        <Link
                          href={`/grade?submission=${row.id}`}
                          onClick={(event) => event.stopPropagation()}
                          aria-label={`Grade submission from ${name} for ${title}, attempt ${row.attempt}`}
                          className="inline-flex min-h-9 items-center gap-1.5 rounded-md text-[13px] font-medium text-accent hover:underline"
                        >
                          <ListChecks size={16} aria-hidden /> Grade
                        </Link>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {(list.data.next || list.data.previous) && (
            <div className="border-t border-line px-4 pb-3">
              <Pager
                data={list.data}
                page={page}
                onChange={setPage}
                label="Submission pages"
              />
            </div>
          )}
        </section>
      )}
    </div>
  );
}

type SubmissionView = "files" | "runs" | "info";

function SubmissionDetail({
  submission,
  assignment,
  rubrics,
  refresh,
  close,
}: {
  submission: SubmissionRow;
  assignment?: string;
  rubrics: RubricRow[];
  refresh: () => void;
  close: () => void;
}) {
  const { can } = useCohortAccess();
  const router = useRouter();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, []);
  const [selectedView, show] = useState<SubmissionView>("files");
  const [rubric, setRubric] = useState("");
  const staleRubric = !!rubric && !rubrics.some((row) => row.id === rubric);
  const { saving, run, error } = useWrite();
  const canReadRuns = can("run.read") || can("run.read_own");
  const view = selectedView === "runs" && !canReadRuns ? "files" : selectedView;
  const [historyPage, setHistoryPage] = useState(1);
  const runList = `/runs/?submission=${submission.id}&ordering=-created_at,-id`;
  const runs = useSWR<Paginated<Run>>(canReadRuns ? runList : null, fetcher, {
    refreshInterval: pollRuns,
  });
  const older = useSWR<Paginated<Run>>(
    canReadRuns && view === "runs" && historyPage > 1
      ? runList + "&page=" + historyPage
      : null,
    fetcher,
    { refreshInterval: pollRuns },
  );
  const history = historyPage > 1 ? older : runs;
  const newest = canReadRuns && !runs.error ? runs.data?.results[0] : undefined;

  const when = new Date(submission.submitted_at || submission.created_at);
  const name = submission.learner?.display_name || "Anonymous";
  const size = formatBytes(
    submission.assets.reduce((sum, row) => sum + row.size_bytes, 0),
  );
  const fileCount = submission.asset_count;
  const runCount = runs.data?.count;
  const resultLabel = can("run.read") ? "grading run" : "released result";
  const tabs: SceneChoice<SubmissionView>[] = [
    {
      id: "files",
      label: "Files",
      scene: "files",
      description: `${fileCount} ${fileCount === 1 ? "file" : "files"} · ${size} in this attempt.`,
    },
    {
      id: "runs",
      label: "Grading history",
      scene: "results",
      description:
        runCount === undefined
          ? "Review the results available for this attempt."
          : `${runCount} ${resultLabel}${runCount === 1 ? "" : "s"} for this attempt.`,
    },
    {
      id: "info",
      label: "Submission details",
      scene: "inspect",
      description: `${sourceTitle(submission.source)} · Attempt ${submission.attempt} · ${when.toLocaleString()}`,
    },
  ];
  return (
    <div className="min-w-0 space-y-3 sm:space-y-5 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={close}
          className="inline-flex min-h-8 items-center gap-2 text-[13px] text-ink-muted hover:text-ink"
        >
          <ArrowLeft size={16} aria-hidden className="rtl:rotate-180" /> All
          submissions
        </button>
        {(can("rubric.read") || can("submission.write")) && (
          <Link
            href={"/assignments/" + submission.assignment}
            className="inline-flex min-h-8 items-center gap-2 text-[13px] text-ink-muted hover:underline"
          >
            <BookOpen aria-hidden size={16} />
            Assignment brief
          </Link>
        )}
      </div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1
            className="text-[clamp(1.5rem,2.4vw,2rem)] font-semibold leading-tight tracking-[-.035em]"
            tabIndex={-1}
            ref={heading}
          >
            {assignment || submission.external_ref || "Submission"}
          </h1>
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-ink-muted">
            {submission.learner && can("submission.read") ? (
              <Link
                href={"/learners/" + submission.learner.id}
                title="Learner portfolio"
                className="inline-flex min-h-7 items-center gap-1.5 font-medium text-ink hover:underline"
              >
                <UserRound size={16} aria-hidden />
                {name}
              </Link>
            ) : (
              <span>{name}</span>
            )}
            <span>Attempt {submission.attempt}</span>
            <time
              className="inline-flex items-center gap-1.5"
              dateTime={when.toISOString()}
            >
              <CalendarDays size={15} aria-hidden />
              {when.toLocaleString(undefined, {
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </time>
            {submission.is_late && (
              <span className="font-medium text-warn">Late</span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {newest && <StatusPill status={newest.status} />}
          {newest && (
            <Link
              href={"/runs/" + newest.id}
              className="inline-flex min-h-10 items-center gap-2 rounded-md border border-line-strong bg-surface px-3 text-sm font-medium hover:border-accent"
            >
              <ListChecks aria-hidden size={17} />
              {newest.grade && !activeRun(newest)
                ? "View grade · " +
                  Number(newest.grade.percentage.toFixed(1)) +
                  "%"
                : "Latest run"}
            </Link>
          )}
        </div>
      </div>
      {runs.error && (view !== "runs" || historyPage > 1) && (
        <ErrorNote error={runs.error} onRetry={() => void runs.mutate()} />
      )}
      {canGradeCollected(can) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="min-w-0 flex-[1_1_15rem]">
            <h2 className="text-sm font-semibold">Grade this submission</h2>
            <p className="mt-1 text-[13px] text-ink-muted">
              {submission.source === "upload"
                ? "Choose a rubric, judges and tests for the uploaded files."
                : `Choose a rubric, judges and tests for work from ${sourceTitle(submission.source)}.`}
              {newest && " You can still view earlier runs in Grading history."}
            </p>
          </div>
          <Link
            href={`/grade?submission=${submission.id}`}
            className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-accent px-3 text-[13px] font-medium text-white hover:brightness-110"
          >
            <ListChecks size={16} aria-hidden /> Set up grading
          </Link>
        </div>
      )}
      {can("run.execute") && !runs.error && runs.data?.count === 0 && (
        <details className="text-[13px]">
          <summary className="cursor-pointer font-medium text-ink-muted">
            Quick start with workspace settings or a pipeline
          </summary>
          <Card
            title="Use default judges and tests"
            subtitle="Metered judges count toward your workspace’s model budget."
          >
            <div className="flex flex-wrap items-center gap-2">
              <select
                className={filterStyle + " flex-1"}
                aria-label="Grading rubric"
                value={rubric}
                disabled={saving}
                onChange={(event) => setRubric(event.target.value)}
              >
                <option value="">Default rubric</option>
                {staleRubric && (
                  <option value={rubric} disabled>
                    Unavailable rubric
                  </option>
                )}
                {rubrics.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.title} · v{row.version}
                  </option>
                ))}
              </select>
              <Button
                tone="primary"
                disabled={saving || staleRubric}
                onClick={async () => {
                  const result = await run(() =>
                    write.evaluate(submission.id, rubric || undefined),
                  );
                  if (!result || !heading.current) return;
                  runs.mutate();
                  refresh();
                  router.push(`/runs/${result.run.id}`);
                }}
              >
                {saving ? "Starting…" : "Start grading"}
              </Button>
            </div>
            {staleRubric && (
              <p role="alert" className="mt-2 text-xs text-warn">
                Choose an available rubric before grading.
              </p>
            )}
            <FormErrors error={error} />
          </Card>
        </details>
      )}

      <SceneExplorer
        title="Explore this submission"
        label="Submission views"
        items={canReadRuns ? tabs : tabs.filter(({ id }) => id !== "runs")}
        current={view}
        onSelect={show}
      />
      {view === "files" && (
        <div className="panel overflow-hidden">
          <Files
            submission={submission}
            run={can("run.read") ? newest : undefined}
            allowPreview={can("submission.read") && can("run.override")}
          />
        </div>
      )}
      {view === "info" && (
        <div className="max-w-3xl">
          <dl className="divide-y divide-line text-sm">
            {[
              ["Learner", name],
              ["Email", submission.learner?.email],
              ["Source", sourceTitle(submission.source)],
              ["Reference", submission.external_ref],
              ["Submitted", when.toLocaleString()],
              ["Files", String(submission.asset_count)],
              ["Total size", size],
            ].map(([label, value]) =>
              value ? (
                <div
                  key={label}
                  className="grid grid-cols-[minmax(6rem,30%)_minmax(0,1fr)] gap-3 py-3"
                >
                  <dt className="text-ink-muted">{label}</dt>
                  <dd>{value}</dd>
                </div>
              ) : null,
            )}
          </dl>
          {Object.keys(submission.metadata ?? {}).length > 0 && (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer py-2 font-medium">
                Detected file metadata
              </summary>
              <pre className="mt-2 max-h-80 overflow-auto rounded-md bg-surface-muted p-4 font-mono text-xs">
                {JSON.stringify(submission.metadata, null, 2)}
              </pre>
            </details>
          )}
        </div>
      )}
      {view === "runs" && canReadRuns && (
        <Card
          flush
          title="Runs"
          subtitle={
            runCount !== undefined && !runs.error
              ? `${runCount} ${can("run.read") ? "for this submission" : "released"}`
              : undefined
          }
        >
          {history.error ? (
            <div className="space-y-2">
              <ErrorNote
                error={history.error}
                onRetry={() => void history.mutate()}
              />
              {historyPage > 1 && (
                <Button onClick={() => setHistoryPage(1)}>
                  Show latest runs
                </Button>
              )}
            </div>
          ) : history.isLoading ? (
            <Loading />
          ) : (
            <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
              {history.data?.count === 0 && !can("run.read") ? (
                <Empty>No results have been released yet.</Empty>
              ) : (
                <RunHistory
                  runs={history.data?.results ?? []}
                  page={historyPage}
                />
              )}
              {history.data && (
                <Pager
                  data={history.data}
                  page={historyPage}
                  onChange={setHistoryPage}
                  label="Grading history pages"
                />
              )}
              {historyPage === 1 &&
                newest &&
                (can("run.override") || can("run.execute")) && (
                  <RunActions
                    key={newest.id}
                    run={newest}
                    onChanged={() => {
                      runs.mutate();
                      refresh();
                    }}
                  />
                )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

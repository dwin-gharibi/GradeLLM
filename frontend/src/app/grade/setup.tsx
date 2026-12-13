"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import {
  ArrowLeft,
  ChartColumn,
  Bot,
  ExternalLink,
  FlaskConical,
  LoaderCircle,
  Play,
  RefreshCw,
  RotateCcw,
  ClipboardCheck,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import useSWR, { useSWRConfig } from "swr";

import { JudgePicker, panelDefaults } from "@/components/judge-picker";
import { Icon } from "@/components/icon";
import { Notice } from "@/components/notice";
import { Button, FormErrors, useWrite } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import {
  fetcher,
  request,
  type JudgeDescription,
  type Paginated,
  type Run,
  type TestCatalogue,
} from "@/lib/api";
import { write } from "@/lib/panels";
import type { Brief } from "./brief";
import { GradeSection, sheet } from "./section";
import type { Solution } from "./solution";
import type { Collected } from "./collected";

const SuiteEditor = dynamic(
  () =>
    import("@/components/panels/suite-editor").then(
      (module) => module.SuiteEditor,
    ),
  { loading: () => <Loading label="Opening test editor" /> },
);

interface Options {
  brief_revision: string;
  panel: string[];
  panel_enabled: boolean;
  max_panel_size: number;
  tests_enabled: boolean;
  suites: {
    id: string;
    title: string;
    slug: string;
    criterion_key: string;
    active_cases: number;
    can_score: boolean;
  }[];
}

class BriefChangedError extends Error {}

function toggle(values: string[], id: string) {
  return values.includes(id)
    ? values.filter((value) => value !== id)
    : [...values, id];
}

export function SetupStep({
  brief,
  solution,
  existing,
  canAuthor,
  onNavigationLock,
  back,
}: {
  brief: Brief;
  solution: Solution;
  existing?: Collected;
  canAuthor: boolean;
  onNavigationLock?: (locked: boolean) => void;
  back: () => void;
}) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { run, saving, error } = useWrite();
  const { assignment, rubric } = brief;
  const optionsPath = `/assignments/${assignment.id}/grading-options/?rubric=${rubric.id}`;
  const options = useSWR<Options>(optionsPath, fetcher);
  const panelEnabled = options.data?.panel_enabled;
  const catalogue = useSWR<{ judges: JudgeDescription[] }>(
    panelEnabled ? "/judges/" : null,
    fetcher,
  );
  const judges = panelEnabled ? catalogue.data?.judges : [];
  const [editing, setEditing] = useState(false);
  const tests = useSWR<TestCatalogue>(
    editing ? "/test-catalogue/" : null,
    fetcher,
  );
  const [selectedJudges, setJudges] = useState<string[] | null>(null);
  const [excluded, setExcluded] = useState<string[]>([]);
  const [accepted, setAccepted] = useState<Pick<Collected, "id" | "attempt">>();
  const submission = accepted?.id;
  const attempt = useRef<{ value: Solution; token: string } | null>(null);
  const [started, setStarted] = useState("");
  const locked = Boolean(saving || editing || submission || started);
  useEffect(() => {
    onNavigationLock?.(locked);
  }, [locked, onNavigationLock]);

  function refreshChoices() {
    void options.mutate();
    if (panelEnabled) void catalogue.mutate();
  }

  if ((!options.data && options.error) || (!judges && catalogue.error))
    return (
      <div className="space-y-3">
        <ErrorNote
          title="Couldn’t load judges and tests"
          error={options.error || catalogue.error}
          onRetry={refreshChoices}
          retrying={options.isValidating || catalogue.isValidating}
        />
        {!locked && (
          <Button onClick={back}>
            <ArrowLeft size={16} aria-hidden /> Back
          </Button>
        )}
      </div>
    );
  if (!options.data || !judges)
    return <Loading label="Checking available judges and tests" />;

  const settings = options.data;
  const available = judges.filter((judge) => judge.available);
  const defaults = panelDefaults(settings.panel, available);
  const panel = settings.panel_enabled
    ? (selectedJudges ?? defaults.selected)
    : [];
  const active = settings.tests_enabled
    ? settings.suites.filter(
        (suite) => suite.active_cases > 0 && !excluded.includes(suite.id),
      )
    : [];
  const missingScoringTests =
    !settings.panel_enabled && !active.some((suite) => suite.can_score);
  const executionCriterion = rubric.criteria.find(
    ({ weight, modality_weights: weights }) =>
      weight > 0 &&
      (weights?.execution > 0 ||
        !Object.values(weights ?? {}).some((value) => value > 0)),
  );
  const unavailable = panel.filter(
    (name) => !available.some((judge) => judge.name === name),
  );
  const invalidPanel =
    settings.panel_enabled &&
    (!panel.length ||
      panel.length > settings.max_panel_size ||
      unavailable.length > 0);
  const invalid = invalidPanel || missingScoringTests;
  const cases = active.reduce((sum, suite) => sum + suite.active_cases, 0);
  const paid = available.some(
    (judge) => panel.includes(judge.name) && judge.costs_money,
  );

  async function verifyChoices() {
    const assignmentPath = `/assignments/${assignment.id}/`;
    const rubricPath = `/rubrics/${rubric.id}/`;
    const [question, scale, choices, registry, current] = await Promise.all([
      request<Brief["assignment"]>(assignmentPath),
      request<Brief["rubric"]>(rubricPath),
      request<Options>(optionsPath),
      settings.panel_enabled
        ? request<{ judges: JudgeDescription[] }>("/judges/")
        : undefined,
      existing ? request<Collected>(`/submissions/${existing.id}/`) : undefined,
    ]);
    if (existing) {
      const files = (row: Collected) =>
        JSON.stringify(
          row.assets
            .map(({ id, path, content_hash }) => [id, path, content_hash])
            .sort(([a], [b]) => a.localeCompare(b)),
        );
      if (
        !current ||
        current.id !== existing.id ||
        current.attempt !== existing.attempt ||
        current.assignment !== assignment.id ||
        current.learner?.id !== existing.learner?.id ||
        !current.assets.length ||
        files(existing) !== files(current)
      ) {
        throw new Error(
          "The submission changed. Reopen it in Submissions to review the current assignment and files.",
        );
      }
    }
    if (
      question.slug !== assignment.slug ||
      question.title !== assignment.title ||
      question.due_at !== assignment.due_at ||
      question.late_penalty_per_day !== assignment.late_penalty_per_day ||
      question.instructions !== assignment.instructions ||
      question.description !== assignment.description ||
      choices.brief_revision !== settings.brief_revision ||
      scale.criteria?.some(
        (row, index) =>
          row.title !== rubric.criteria[index]?.title ||
          row.description !== rubric.criteria[index]?.description,
      ) ||
      scale.fingerprint !== rubric.fingerprint
    ) {
      function updateLibrary<T extends { id: string }>(path: string, fresh: T) {
        return mutate<Paginated<T>>(
          (key) =>
            typeof key === "string" &&
            key.startsWith(path + "?page_size=200&search="),
          (page) =>
            page && {
              ...page,
              results: page.results.map((row) =>
                row.id === fresh.id ? fresh : row,
              ),
            },
        );
      }
      await Promise.all([
        mutate(assignmentPath, question, { revalidate: false }),
        mutate(rubricPath, scale, { revalidate: false }),
        mutate(optionsPath, choices, { revalidate: false }),
        updateLibrary("/assignments/", question),
        updateLibrary("/rubrics/", scale),
      ]);
      throw new BriefChangedError(
        submission
          ? "The question or rubric changed. Review the changes with your saved solution."
          : "The question or rubric changed. Return to Question to review it. Your solution is still here.",
      );
    }
    const judgeChanged = panel.some((name) => {
      const before = available.find((judge) => judge.name === name);
      const now = registry?.judges.find((judge) => judge.name === name);
      return (
        !now?.available ||
        before?.model !== now.model ||
        before?.provider !== now.provider ||
        before?.costs_money !== now.costs_money
      );
    });
    if (judgeChanged || JSON.stringify(choices) !== JSON.stringify(settings)) {
      await options.mutate(choices, { revalidate: false });
      if (registry) await catalogue.mutate(registry, { revalidate: false });
      throw new Error(
        "The available judges or tests changed. Review your selections before starting the run.",
      );
    }
  }

  async function start() {
    if (saving || invalid || started || editing) return;
    await run(async () => {
      if (attempt.current?.value !== solution) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        const token = Array.from(bytes, (n) =>
          n.toString(16).padStart(2, "0"),
        ).join("");
        attempt.current = { value: solution, token };
      }
      const grading_request_id = attempt.current.token;
      await verifyChoices();
      let reviewed = accepted ?? existing;
      if (!reviewed) {
        const payload = {
          grading_request_id,
          assignment: assignment.slug,
          source: "upload",
          auto_evaluate: false,
          learner_name: solution.name.trim(),
          learner_email: solution.email.trim(),
          files: solution.text.trim()
            ? [{ path: solution.path.trim(), content: solution.text }]
            : [],
        };
        const saved = await write.submit(payload, solution.uploads);
        const { id, attempt } = saved.submission;
        reviewed = { id, attempt };
        setAccepted(reviewed);
        void mutate(
          (key) => typeof key === "string" && key.startsWith("/submissions/"),
        );
      }
      if (!Number.isInteger(reviewed.attempt) || reviewed.attempt < 1) {
        throw new Error("Reopen the submission to confirm its attempt number.");
      }
      const created = await request<{ run: Run }>("/runs/", {
        method: "POST",
        body: JSON.stringify({
          grading_request_id,
          submission: reviewed.id,
          reviewed_attempt: reviewed.attempt,
          rubric: rubric.id,
          reviewed_brief: settings.brief_revision,
          options: {
            ...(settings.panel_enabled ? { judges: panel } : {}),
            ...(canAuthor
              ? { test_suite_ids: active.map((suite) => suite.id) }
              : {}),
          },
        }),
      });
      setStarted(created.run.id);
      void mutate(
        (key) =>
          typeof key === "string" &&
          (key.startsWith("/runs/") || key.startsWith("/submissions/?")),
      );
      router.push(`/runs/${created.run.id}`);
      return created.run;
    });
  }

  return (
    <div className="space-y-4">
      <fieldset className={sheet} disabled={saving || Boolean(started)}>
        {(options.error || catalogue.error) && (
          <ErrorNote
            title="Refresh the available choices before grading"
            error={options.error || catalogue.error}
            onRetry={refreshChoices}
            retrying={options.isValidating || catalogue.isValidating}
          />
        )}
        <GradeSection
          icon={Bot}
          title="Judge panel"
          subtitle={
            settings.panel_enabled
              ? `Choose up to ${settings.max_panel_size} ${settings.max_panel_size === 1 ? "judge" : "judges"} to read the instructions and solution.`
              : "The judge panel is off for this assignment."
          }
          action={
            <Link
              href="/judges"
              target="_blank"
              rel="noopener"
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
            >
              Manage judges <ExternalLink size={14} aria-hidden />
            </Link>
          }
        >
          {settings.panel_enabled && (
            <>
              <JudgePicker
                usable={available}
                defaults={defaults}
                choice={selectedJudges}
                onChange={setJudges}
                limit={settings.max_panel_size}
                scope="assignment"
              />
              {unavailable.length > 0 && (
                <div className="mt-2 space-y-2">
                  {unavailable.map((name) => (
                    <button
                      className="inline-flex items-center gap-2 rounded-lg bg-warn-soft px-3 py-2 text-[13px] text-warn"
                      type="button"
                      key={name}
                      onClick={() => setJudges(toggle(panel, name))}
                    >
                      <Icon name="close" size={16} />
                      Remove unavailable judge {name}
                    </button>
                  ))}
                </div>
              )}
              {invalidPanel && !unavailable.length && (
                <Notice tone="warning" className="mt-3">
                  {panel.length
                    ? `Reduce the panel to ${settings.max_panel_size} judges or fewer.`
                    : available.length
                      ? "Choose at least one available judge to continue."
                      : "No judges are available. Check Manage judges, then refresh the list."}
                </Notice>
              )}
              <button
                type="button"
                className="mt-3 inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
                disabled={catalogue.isValidating}
                onClick={refreshChoices}
              >
                <RefreshCw
                  size={14}
                  aria-hidden
                  className={
                    catalogue.isValidating ? "motion-safe:animate-spin" : ""
                  }
                />{" "}
                Refresh judges
              </button>
              {panel.length === 1 && panel[0] === "heuristic" && (
                <Notice
                  tone="warning"
                  icon={ClipboardCheck}
                  role="note"
                  className="mt-3"
                  title="Review the answer before release"
                >
                  The heuristic judge cannot interpret the meaning of an answer.
                  Check the work against the rubric before releasing the grade.
                </Notice>
              )}
              {judges.length > available.length && (
                <details className="mt-3 text-xs text-ink-muted">
                  <summary className="cursor-pointer">
                    Unavailable judges ({judges.length - available.length})
                  </summary>
                  <ul className="mt-2 space-y-1">
                    {judges
                      .filter((row) => !row.available)
                      .map((row) => (
                        <li key={row.name}>
                          {row.name} ·{" "}
                          {row.reason || "Unavailable on this deployment"}
                        </li>
                      ))}
                  </ul>
                </details>
              )}
            </>
          )}
        </GradeSection>

        <GradeSection
          icon={FlaskConical}
          title="Test suites"
          subtitle={
            !settings.tests_enabled
              ? "Test suites or sandbox execution are disabled in grading settings."
              : !executionCriterion
                ? "This rubric gives no points for execution. Tests can still provide evidence."
                : canAuthor
                  ? "Choose tests for this run. You can reuse new suites on this assignment."
                  : "This run uses the instructor’s active test suites."
          }
          action={
            canAuthor &&
            settings.tests_enabled && (
              <Button onClick={() => setEditing(true)} disabled={editing}>
                <Icon name="plus" size={15} /> Add test suite
              </Button>
            )
          }
        >
          {settings.tests_enabled && (
            <div className="space-y-3">
              {settings.suites.length ? (
                <ul className="divide-y divide-line">
                  {settings.suites.map((suite) => {
                    const criterion = rubric.criteria.find(
                      (row) => row.key === suite.criterion_key,
                    );
                    return (
                      <li key={suite.id}>
                        <label className="flex cursor-pointer items-center gap-3 py-3">
                          <input
                            type="checkbox"
                            className="size-4 shrink-0 accent-[rgb(var(--accent))]"
                            checked={active.some(
                              (item) => item.id === suite.id,
                            )}
                            disabled={!canAuthor || !suite.active_cases}
                            onChange={() =>
                              setExcluded(toggle(excluded, suite.id))
                            }
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-medium">
                              {suite.title}
                            </span>
                            <span className="text-xs text-ink-muted">
                              {criterion
                                ? `${criterion.title} · ${suite.can_score ? "Counts toward execution" : "No execution points"}`
                                : suite.criterion_key
                                  ? "Evidence only · Criterion missing from this rubric"
                                  : "Evidence only"}
                            </span>
                          </span>
                          <span className="text-xs tabular-nums text-ink-muted">
                            {suite.active_cases} active
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="well p-3 text-sm text-ink-muted">
                  {canAuthor
                    ? "No test suites are active. Add a test suite or enable one in Manage tests."
                    : "No test suites are active for this assignment and rubric."}
                </p>
              )}
              <div className="flex flex-wrap items-center gap-3 text-[13px] text-accent">
                <Link
                  href="/settings/tests"
                  target="_blank"
                  rel="noopener"
                  className="inline-flex items-center gap-1.5 hover:underline"
                >
                  Manage tests <ExternalLink size={14} aria-hidden />
                </Link>
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 hover:underline"
                  disabled={options.isValidating}
                  onClick={() => options.mutate()}
                >
                  <RefreshCw
                    size={14}
                    aria-hidden
                    className={
                      options.isValidating ? "motion-safe:animate-spin" : ""
                    }
                  />{" "}
                  Refresh suites
                </button>
              </div>
              {cases > 0 && (
                <p className="text-xs text-ink-muted">
                  Tests run in a sandbox. Open Tests on the run to see each
                  result.
                </p>
              )}
            </div>
          )}
          {executionCriterion &&
            settings.panel_enabled &&
            !active.some((suite) => suite.can_score) && (
              <Notice
                tone="warning"
                title="Test results count toward this grade"
                className="mt-3"
              >
                No scoring suite is selected. If there is no other execution
                evidence, the grade may need human review.
              </Notice>
            )}
          {missingScoringTests && (
            <Notice
              tone="warning"
              title="This run needs a scoring method"
              className="mt-3"
            >
              {settings.tests_enabled
                ? "The judge panel is off. Select an active suite that awards execution points for a rubric criterion."
                : "Both the judge panel and tests are off. Enable one in grading settings before continuing."}
            </Notice>
          )}
        </GradeSection>
        {editing &&
          !tests.data &&
          (tests.error ? (
            <div>
              <ErrorNote error={tests.error} />
              <Button onClick={() => setEditing(false)}>Close</Button>
            </div>
          ) : (
            <Loading label="Loading the test editor" />
          ))}
        <FormErrors
          error={error}
          title={
            submission
              ? "Solution saved. Couldn’t confirm the run."
              : "Couldn’t start grading"
          }
          action={
            (submission || existing) && (
              <Link
                href={`/submissions?id=${submission ?? existing?.id}`}
                className="font-medium underline underline-offset-2"
              >
                View submission
              </Link>
            )
          }
        >
          {submission &&
            (error instanceof BriefChangedError ? (
              <Link
                href={`/grade?submission=${submission}`}
                className="font-medium underline underline-offset-2"
              >
                Review updated question and rubric
              </Link>
            ) : (
              "Retrying will use the same submission."
            ))}
        </FormErrors>
        <div className="border-t border-line pt-5">
          <p className="text-sm font-semibold" aria-live="polite">
            {panel.length} judge{panel.length === 1 ? "" : "s"} · {cases} test
            case{cases === 1 ? "" : "s"} · {rubric.total_points} points
          </p>
          <p className="mt-1 text-xs leading-relaxed text-ink-muted">
            {paid && "This panel includes metered models. "}
            {existing
              ? "Starting a new run keeps the original attempt and files."
              : "Grading saves this attempt."}{" "}
            The workspace’s budget and release rules apply.
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            {!submission && (
              <Button onClick={back} disabled={locked}>
                <ArrowLeft size={16} aria-hidden /> Back
              </Button>
            )}
            {!started && (
              <Button
                tone="primary"
                className="ms-auto"
                disabled={
                  invalid ||
                  saving ||
                  editing ||
                  options.isValidating ||
                  catalogue.isValidating ||
                  Boolean(options.error || catalogue.error)
                }
                onClick={start}
              >
                {saving ? (
                  <LoaderCircle
                    className="motion-safe:animate-spin"
                    size={16}
                    aria-hidden
                  />
                ) : submission ? (
                  <RotateCcw size={16} aria-hidden />
                ) : (
                  <Play size={16} aria-hidden />
                )}
                {saving
                  ? "Starting…"
                  : submission
                    ? "Retry grading"
                    : "Start grading"}
              </Button>
            )}
            {started && (
              <Link
                className="ms-auto inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"
                href={`/runs/${started}`}
              >
                <ChartColumn size={16} aria-hidden /> Open results
              </Link>
            )}
          </div>
        </div>
      </fieldset>
      {editing && tests.data && (
        <SuiteEditor
          initial={{
            assignment: assignment.id,
            criterion_key: executionCriterion?.key ?? "",
            cases: [],
          }}
          criteria={rubric.criteria}
          catalogue={tests.data}
          assignments={[assignment]}
          onSaved={() => {
            void options.mutate();
          }}
          onClose={() => setEditing(false)}
        />
      )}
    </div>
  );
}

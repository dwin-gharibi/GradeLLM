"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import {
  CloudDownload,
  ExternalLink,
  FileText,
  FolderOpen,
  Library,
  Paperclip,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";
import useSWR from "swr";

import { Icon } from "@/components/icon";
import {
  actionLink,
  canGradeWork,
  useCohortAccess,
} from "@/components/cohort-controls";
import { ExtensionHeader } from "@/components/extension-header";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { SceneExplorer } from "@/components/scene-explorer";
import { fetcher, type Paginated } from "@/lib/api";
import type { AssignmentRow } from "@/lib/panels";

import { QuestionStep, type Brief } from "./brief";
import { blankSolution, SolutionStep } from "./solution";
import { canGradeCollected, sourceTitle, type Collected } from "./collected";
import { SavedWork } from "./saved-work";

const SetupStep = dynamic(
  () => import("./setup").then((module) => module.SetupStep),
  { loading: () => <Loading label="Opening grading settings" /> },
);

const STEPS = [
  {
    id: "question",
    label: "Question",
    scene: "rubric",
    description: "Check the instructions, rubric version and total points.",
  },
  {
    id: "solution",
    label: "Solution",
    scene: "files",
    description:
      "Grading saved work keeps the attempt number and all earlier results.",
  },
  {
    id: "setup",
    label: "Judges & tests",
    scene: "checklist",
    description: "Results open automatically when the grading run starts.",
  },
  {
    id: "results",
    label: "Results",
    scene: "score",
    description: "Review the score, evidence and feedback before release.",
  },
] as const;

export default function GradePage() {
  return (
    <Suspense fallback={<Loading />}>
      <GradeEntry />
    </Suspense>
  );
}

function GradeEntry() {
  const { me, can } = useCohortAccess();
  const params = useSearchParams();
  const submissionId = params.get("submission");
  const allowed = canGradeCollected(can);
  const saved = useSWR<Paginated<Collected>>(
    allowed && submissionId
      ? `/submissions/?id=${encodeURIComponent(submissionId)}`
      : null,
    fetcher,
  );
  const submission = saved.data?.results.find((row) => row.id === submissionId);
  const assignmentId = submissionId
    ? submission?.assignment
    : params.get("assignment");
  const assignment = useSWR<AssignmentRow>(
    allowed && assignmentId
      ? `/assignments/${encodeURIComponent(assignmentId)}/`
      : null,
    fetcher,
  );
  if (!me) return <Loading />;
  if (!allowed) {
    return (
      <ExtensionHeader
        scene="input"
        title="Grade a solution"
        actions={
          <Link href="/submissions" className={actionLink}>
            Open submissions
          </Link>
        }
      >
        Ask a workspace administrator for permission to read rubrics,
        submissions and results, and to start grading runs.
      </ExtensionHeader>
    );
  }
  if (submissionId && !submission) {
    if (!saved.data && !saved.error)
      return <Loading label="Opening submission" />;
    return (
      <div className="space-y-4">
        <ErrorNote
          error={
            saved.error ||
            new Error("This submission is unavailable in this workspace.")
          }
        />
        <Link href="/submissions" className={actionLink}>
          Choose another submission
        </Link>
      </div>
    );
  }
  if (assignment.error && !assignment.data)
    return (
      <div className="space-y-4">
        <ErrorNote error={assignment.error} />
        <Link href="/grade" className={actionLink}>
          Choose another question
        </Link>
      </div>
    );
  if (assignmentId && !assignment.data) return <Loading />;
  return (
    <GradingSession
      key={JSON.stringify([
        me.active_tenant,
        me.name,
        assignmentId,
        submissionId,
      ])}
      initial={assignment.data}
      submission={submission}
      chooseSaved={params.get("from") === "submissions"}
      canUpload={canGradeWork(can)}
      canImport={can("integration.manage")}
      canAuthor={can("rubric.write")}
    />
  );
}

function GradingSession({
  canAuthor,
  canUpload,
  canImport,
  initial,
  submission,
  chooseSaved,
}: {
  canAuthor: boolean;
  canUpload: boolean;
  canImport: boolean;
  initial?: AssignmentRow;
  submission?: Collected;
  chooseSaved: boolean;
}) {
  const [step, setStep] = useState(0);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [navigationLocked, setNavigationLocked] = useState(false);
  const [openedSetup, setOpenedSetup] = useState(false);
  const [solution, setSolution] = useState(blankSolution);
  const [saved, setSaved] = useState(submission);
  const [useSaved, setUseSaved] = useState(
    Boolean(submission) || !canUpload || chooseSaved,
  );
  const existing = useSaved ? saved : undefined;
  const focus = useRef<HTMLDivElement>(null);

  function go(next: number) {
    if (navigationLocked) return;
    if (next === 2) setOpenedSetup(true);
    setStep(next);
    requestAnimationFrame(() => {
      focus.current?.focus({ preventScroll: true });
      focus.current?.scrollIntoView({ block: "start" });
    });
  }

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene={step === 0 ? "question" : step === 1 ? "input" : "judge"}
        title="Grade a solution"
        actions={
          step === 0 &&
          !submission && (
            <>
              <Link
                className={actionLink}
                href={
                  initial
                    ? `/submissions?assignment=${initial.id}`
                    : "/submissions"
                }
              >
                <FolderOpen size={16} aria-hidden /> Browse existing submissions
              </Link>
              {canImport && (
                <Link
                  className={actionLink}
                  href="/integrations?view=catalog&task=import"
                >
                  <CloudDownload size={16} aria-hidden /> Import from a service
                </Link>
              )}
            </>
          )
        }
      >
        {step === 0
          ? submission
            ? "Review the assignment and choose a rubric for this submission."
            : "Choose a question and rubric, then select or add a submission."
          : step === 1
            ? "Check the learner and files before choosing judges and tests."
            : "Check which judges and tests will contribute to the grade."}
      </ExtensionHeader>

      <div
        ref={focus}
        tabIndex={-1}
        role="region"
        aria-label={`Step ${step + 1} of ${STEPS.length}, ${STEPS[step].label}`}
        className="scroll-mt-20 rounded-xl outline-none"
      >
        <SceneExplorer
          stepper
          title={`Step ${step + 1} of ${STEPS.length}`}
          label="Grading progress"
          current={STEPS[step].id}
          items={STEPS.map((item, index) => ({
            ...item,
            description:
              item.id === "solution" && !useSaved
                ? "Match each file name to the one expected by the assignment."
                : item.description,
            disabled: navigationLocked || index >= step,
            ariaLabel:
              index < step && !navigationLocked
                ? `Back to ${item.label}`
                : item.label,
          }))}
          onSelect={(id) => {
            const previous = STEPS.findIndex((item) => item.id === id);
            if (previous >= 0 && previous < step) go(previous);
          }}
        />
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_16rem] xl:gap-8">
        <div className="min-w-0">
          {step === 0 && (
            <QuestionStep
              initial={brief}
              linked={initial}
              fixedAssignment={Boolean(submission)}
              canAuthor={canAuthor && (canUpload || Boolean(submission))}
              onReady={(value) => {
                if (saved && saved.assignment !== value.assignment.id)
                  setSaved(undefined);
                setBrief(value);
                go(1);
              }}
            />
          )}
          {step === 1 && canUpload && !submission && (
            <div
              className="mb-4 flex flex-wrap gap-2"
              role="group"
              aria-label="Solution source"
            >
              {[
                { value: false, label: "Paste or upload", Icon: Paperclip },
                { value: true, label: "Existing submission", Icon: FolderOpen },
              ].map(({ value, label, Icon }) => (
                <button
                  key={label}
                  type="button"
                  aria-pressed={useSaved === value}
                  className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line px-3 text-[13px] font-medium hover:border-accent aria-pressed:border-accent/50 aria-pressed:bg-accent-soft aria-pressed:text-accent"
                  onClick={() => setUseSaved(value)}
                >
                  <Icon size={16} aria-hidden /> {label}
                </button>
              ))}
            </div>
          )}
          {step === 1 && useSaved && brief && (
            <SavedWork
              assignment={brief.assignment.id}
              selected={saved}
              onSelect={setSaved}
              back={() => go(0)}
              next={() => go(2)}
            />
          )}
          {step === 1 && !useSaved && (
            <SolutionStep
              value={solution}
              onChange={setSolution}
              back={() => go(0)}
              next={() => go(2)}
            />
          )}
          {brief && openedSetup && (!useSaved || existing) && (
            <div hidden={step !== 2}>
              <SetupStep
                key={
                  brief.assignment.id + brief.rubric.id + (existing?.id ?? "")
                }
                brief={brief}
                solution={solution}
                existing={existing}
                canAuthor={canAuthor}
                onNavigationLock={setNavigationLocked}
                back={() => go(1)}
              />
            </div>
          )}
        </div>
        <aside className="min-w-0 lg:sticky lg:top-5 lg:pt-4">
          {brief && step > 0 ? (
            <Card flush title="Grading summary">
              <div className="space-y-4 text-sm">
                <div>
                  <p className="label mb-1">Assignment</p>
                  <p className="font-semibold">{brief.assignment.title}</p>
                  {brief.assignment.instructions && (
                    <details className="mt-2 text-[13px] text-ink-muted">
                      <summary className="cursor-pointer text-accent">
                        View instructions
                      </summary>
                      <p className="mt-2 max-h-56 overflow-y-auto whitespace-pre-wrap">
                        {brief.assignment.instructions}
                      </p>
                    </details>
                  )}
                </div>
                <div className="border-t border-line pt-3">
                  <p className="label mb-1">Rubric</p>
                  <p>
                    {brief.rubric.title} · v{brief.rubric.version}
                  </p>
                  <p className="mt-1 text-xs text-ink-muted">
                    {brief.rubric.total_points} points ·{" "}
                    {Math.round(brief.rubric.pass_threshold * 100)}% to pass
                  </p>
                </div>
                {step === 2 && existing && (
                  <div className="border-t border-line pt-3">
                    <p className="label mb-1">Existing submission</p>
                    <p>{existing.learner?.display_name || "Anonymous"}</p>
                    <p className="mt-1 text-xs text-ink-muted">
                      {sourceTitle(existing.source)} · Attempt{" "}
                      {existing.attempt} · {existing.assets.length}{" "}
                      {existing.assets.length === 1 ? "file" : "files"}
                    </p>
                  </div>
                )}
                {step === 2 && !existing && (
                  <div className="border-t border-line pt-3">
                    <p className="label mb-1">Solution</p>
                    <p>{solution.name || solution.email || "Anonymous"}</p>
                    <ul className="mt-2 space-y-2 font-mono text-xs text-ink-muted">
                      {solution.text.trim() && (
                        <li className="flex items-start gap-2">
                          <FileText
                            size={14}
                            className="shrink-0"
                            aria-hidden
                          />
                          {solution.path}
                        </li>
                      )}
                      {solution.uploads.map((file) => (
                        <li key={file.name} className="flex items-start gap-2">
                          <FileText
                            size={14}
                            className="shrink-0"
                            aria-hidden
                          />
                          {file.name}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </Card>
          ) : submission ? (
            <Card flush title="Existing submission">
              <p className="text-sm font-semibold">
                {(saved ?? submission).learner?.display_name || "Anonymous"}
              </p>
              <p className="mt-1 text-[13px] text-ink-muted">
                {sourceTitle((saved ?? submission).source)} · Attempt{" "}
                {(saved ?? submission).attempt}
              </p>
              <Link
                href="/submissions"
                className="mt-2 inline-flex text-[13px] font-medium text-accent hover:underline"
              >
                Browse all submissions
              </Link>
            </Card>
          ) : (
            <Card
              flush
              title={
                <span className="flex items-center gap-2">
                  <Library size={18} className="text-accent" aria-hidden />
                  Libraries
                </span>
              }
            >
              <ul className="divide-y divide-line border-t border-line">
                {[
                  ["assignments", "Assignments", "/assignments"],
                  ["rubrics", "Rubrics", "/rubrics"],
                  ["tests", "Test suites", "/settings/tests"],
                  ["judges", "Judges", "/judges"],
                ].map(([icon, label, href]) => (
                  <li key={href}>
                    <Link
                      target="_blank"
                      rel="noopener"
                      className="flex items-center gap-2 py-2.5 text-[13px] font-medium text-accent hover:underline"
                      href={href}
                    >
                      <Icon name={icon} size={16} />
                      {label}
                      <span className="sr-only"> (opens in a new tab)</span>
                      <ExternalLink className="ms-auto" size={14} aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </aside>
      </div>
    </div>
  );
}

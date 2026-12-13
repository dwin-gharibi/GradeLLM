"use client";

import { useState } from "react";
import {
  BookOpen,
  ExternalLink,
  FilePlus2,
  ListChecks,
  LoaderCircle,
  Save,
} from "lucide-react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";

import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
  useWrite,
} from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { actions, GradeSection, sheet } from "./section";
import { SearchBox, useSearchTerm } from "@/components/cohort-controls";
import { fetcher, request, type Paginated } from "@/lib/api";
import type { AssignmentRow, RubricRow } from "@/lib/panels";
import { slugify } from "@/lib/rubric-builder";

export type Brief = { assignment: AssignmentRow; rubric: RubricRow };

function codeFor(title: string) {
  const slug = slugify(title).slice(0, 90) || "question";
  return `${slug}-${Date.now().toString(36)}`;
}

function useLibrarySelection<T extends { id: string }>(
  library: "assignments" | "rubrics",
  page: Paginated<T> | undefined,
  id: string | null | undefined,
) {
  const rows = page?.results ?? [];
  const listed = rows.find((row) => row.id === id);
  const detail = useSWR<T>(
    page && id && !listed ? `/${library}/${encodeURIComponent(id)}/` : null,
    fetcher,
  );
  const item = listed ?? detail.data;
  return {
    rows: listed || !item ? rows : [item, ...rows],
    item,
    pending: Boolean(id && !item && !detail.error),
    error: detail.error,
    retry: () => void detail.mutate(),
  };
}

export function QuestionStep({
  initial,
  linked,
  fixedAssignment = false,
  canAuthor,
  onReady,
}: {
  initial: Brief | null;
  linked?: AssignmentRow;
  fixedAssignment?: boolean;
  canAuthor: boolean;
  onReady: (saved: Brief) => void;
}) {
  const { mutate } = useSWRConfig();
  const [questionId, setQuestionId] = useState(
    initial?.assignment.id ?? linked?.id ?? "",
  );
  const [chosenId, setChosenId] = useState(initial?.rubric.id ?? "");
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [simple, setSimple] = useState(false);
  const [standard, setStandard] = useState("");
  const [points, setPoints] = useState("10");
  const [useTests, setUseTests] = useState(false);
  const [testPercent, setTestPercent] = useState(40);
  const [search, setSearch] = useState("");
  const [rubricSearch, setRubricSearch] = useState("");
  const q = useSearchTerm(search);
  const r = useSearchTerm(rubricSearch);
  const assignments = useSWR<Paginated<AssignmentRow>>(
    `/assignments/?page_size=200&search=${encodeURIComponent(q)}`,
    fetcher,
    { keepPreviousData: true },
  );
  const rubrics = useSWR<Paginated<RubricRow>>(
    `/rubrics/?page_size=200&search=${encodeURIComponent(r)}`,
    fetcher,
    { keepPreviousData: true },
  );
  const { run, error, saving } = useWrite();
  const questions = useLibrarySelection(
    "assignments",
    assignments.data,
    questionId,
  );
  const question = questions.item;
  const targetId = simple ? null : chosenId || question?.default_rubric;
  const library = useLibrarySelection("rubrics", rubrics.data, targetId);
  const scales = library.rows.filter(
    (row) => !row.is_pipeline && row.criteria?.length,
  );
  const scale = targetId
    ? scales.find((row) => row.id === targetId)
    : (scales.find((row) => row.is_default) ?? scales[0]);
  const createScale =
    canAuthor &&
    (simple || (!targetId && !scales.length && !rubricSearch && !r));
  const validQuestion = questionId
    ? question && !questions.error
    : canAuthor && title.trim() && instructions.trim();
  const validScale = createScale
    ? standard.trim() &&
      Number(points) >= 0.01 &&
      Number.isFinite(Number(points))
    : scale && !library.error;

  async function save() {
    if (!validQuestion || !validScale || saving) return;
    await run(async () => {
      let rubric = scale;
      if (createScale) {
        const name = (question?.title ?? title.trim()).slice(0, 220);
        rubric = await request<RubricRow>("/rubrics/", {
          method: "POST",
          body: JSON.stringify({
            title: name + " rubric",
            slug: codeFor(name),
            total_points: Number(points),
            criteria: [
              {
                key: "correctness",
                title: "Correctness",
                description: standard.trim(),
                judge_prompt: standard.trim(),
                weight: Number(points),
                modality_weights: useTests
                  ? {
                      judge: (100 - testPercent) / 100,
                      execution: testPercent / 100,
                    }
                  : { judge: 1 },
              },
            ],
          }),
        });
        setChosenId(rubric.id);
        setSimple(false);
        void mutate(
          (key) => typeof key === "string" && key.startsWith("/rubrics/"),
        );
      }
      if (!rubric) return;
      let assignment = question;
      if (!assignment) {
        assignment = await request<AssignmentRow>("/assignments/", {
          method: "POST",
          body: JSON.stringify({
            title: title.trim(),
            slug: codeFor(title),
            instructions: instructions.trim(),
            default_rubric: rubric.id,
          }),
        });
        void mutate(
          (key) => typeof key === "string" && key.startsWith("/assignments/"),
        );
      }
      onReady({ assignment, rubric });
    });
  }

  if (assignments.error || rubrics.error)
    return <ErrorNote error={assignments.error || rubrics.error} />;
  if (!assignments.data || !rubrics.data)
    return <Loading label="Opening the question library" />;

  return (
    <fieldset disabled={saving} className={sheet}>
      <GradeSection
        icon={BookOpen}
        title="Question"
        subtitle={
          fixedAssignment
            ? "The assignment stays fixed. You can choose a different rubric for this run."
            : canAuthor
              ? "Save a question once and reuse it as an assignment."
              : undefined
        }
      >
        <div className="space-y-4">
          {!fixedAssignment && (assignments.data.count > 200 || search) ? (
            <SearchBox
              label="Search saved questions"
              hint="Find a question"
              value={search}
              onChange={setSearch}
            />
          ) : null}
          <Field label="Question source">
            {(props) => (
              <SelectInput
                {...props}
                disabled={fixedAssignment}
                value={questionId}
                onChange={(event) => {
                  setQuestionId(event.target.value);
                  setChosenId("");
                  setSimple(false);
                }}
              >
                <option value="">
                  {canAuthor ? "Create a question" : "Choose an assignment"}
                </option>
                {questionId && !question && (
                  <option value={questionId} disabled>
                    {questions.pending
                      ? "Loading assignment…"
                      : "Assignment unavailable"}
                  </option>
                )}
                {questions.rows.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.title} · {row.slug}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          {questions.error ? (
            <ErrorNote error={questions.error} onRetry={questions.retry} />
          ) : questions.pending ? (
            <Loading label="Loading assignment" />
          ) : question ? (
            <div className="well max-h-64 overflow-y-auto whitespace-pre-wrap p-4 text-sm leading-6">
              {question.instructions ||
                question.description ||
                "This assignment has no instructions."}
            </div>
          ) : canAuthor ? (
            <>
              <Field label="Question title">
                {(props) => (
                  <TextInput
                    {...props}
                    maxLength={255}
                    value={title}
                    placeholder="Sum two integers"
                    onChange={(event) => setTitle(event.target.value)}
                  />
                )}
              </Field>
              <Field
                label="Question and instructions"
                hint="Include the requirements the judges should use to assess the solution."
              >
                {(props) => (
                  <TextArea
                    {...props}
                    rows={5}
                    value={instructions}
                    placeholder="Describe the task, expected result and any constraints."
                    onChange={(event) => setInstructions(event.target.value)}
                  />
                )}
              </Field>
            </>
          ) : (
            <p className="text-sm text-ink-muted">
              An instructor can add new questions.
            </p>
          )}
        </div>
      </GradeSection>

      <GradeSection
        icon={ListChecks}
        title="Rubric"
        action={
          <Link
            target="_blank"
            rel="noopener"
            href="/rubrics"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
          >
            Rubric builder <ExternalLink size={14} aria-hidden />
          </Link>
        }
      >
        <div className="space-y-3">
          {rubrics.data.count > 200 || rubricSearch ? (
            <SearchBox
              label="Search saved rubrics"
              hint="Find a rubric"
              value={rubricSearch}
              onChange={setRubricSearch}
            />
          ) : null}
          <Field
            label="Scoring rubric"
            hint="Use Pipelines to grade with a multi-stage rubric."
          >
            {(props) => (
              <SelectInput
                {...props}
                value={createScale ? "new" : (scale?.id ?? "")}
                onChange={(event) => {
                  setSimple(event.target.value === "new");
                  setChosenId(
                    event.target.value === "new" ? "" : event.target.value,
                  );
                }}
              >
                {!scale && !createScale && (
                  <option value="" disabled>
                    {library.pending ? "Loading rubric…" : "Choose a rubric"}
                  </option>
                )}
                {scales.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.title} · v{row.version} · {row.total_points} points
                    {question?.default_rubric === row.id
                      ? " · assignment default"
                      : ""}
                  </option>
                ))}
                {canAuthor && (
                  <option value="new">Create a single-criterion rubric</option>
                )}
              </SelectInput>
            )}
          </Field>

          {library.error ? (
            <ErrorNote
              error={library.error}
              title="Choose another rubric or retry"
              onRetry={library.retry}
            />
          ) : library.item && !scale ? (
            <p className="text-sm text-warn" role="status">
              Choose a single-stage rubric with at least one criterion.
            </p>
          ) : null}
          {createScale ? (
            <>
              <Field
                label="What earns full credit?"
                hint="Describe what counts as evidence and when to award partial credit."
              >
                {(props) => (
                  <TextArea
                    {...props}
                    value={standard}
                    placeholder="Give half credit for each measurement with the correct unit."
                    rows={3}
                    onChange={(event) => {
                      setSimple(true);
                      setStandard(event.target.value);
                    }}
                  />
                )}
              </Field>
              <div className="space-y-3 border-y border-line py-4">
                <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
                  <input
                    type="checkbox"
                    checked={useTests}
                    onChange={(event) => {
                      setSimple(true);
                      setUseTests(event.target.checked);
                    }}
                    aria-describedby="test-weight-hint"
                    className="size-4 shrink-0"
                  />
                  Include test results in the score
                </label>
                <p
                  className="text-[13px] leading-5 text-ink-muted"
                  id="test-weight-hint"
                >
                  {useTests
                    ? "Add a scoring test suite in Judges & tests. Missing test results can send the grade to review."
                    : "Judges award all points. Use this for written answers, documents and media."}
                </p>
                {useTests && (
                  <div className="space-y-1">
                    <div className="flex justify-between text-[13px] font-medium tabular-nums">
                      <span>Judges {100 - testPercent}%</span>
                      <span>Tests {testPercent}%</span>
                    </div>
                    <input
                      aria-label="Test weight"
                      aria-valuetext={`${testPercent}% tests, ${100 - testPercent}% judges`}
                      className="block h-6 w-full cursor-pointer accent-[rgb(var(--accent))]"
                      type="range"
                      min={1}
                      max={99}
                      value={testPercent}
                      onChange={(event) =>
                        setTestPercent(Number(event.target.value))
                      }
                    />
                  </div>
                )}
              </div>
              <Field label="Maximum points">
                {(props) => (
                  <TextInput
                    {...props}
                    type="number"
                    min="0.01"
                    step="any"
                    value={points}
                    onChange={(event) => {
                      setSimple(true);
                      setPoints(event.target.value);
                    }}
                  />
                )}
              </Field>
            </>
          ) : (
            scale && (
              <ul className="divide-y divide-line rounded-lg border border-line px-3">
                {scale.criteria.map((row) => (
                  <li
                    key={row.id}
                    className="flex items-baseline justify-between gap-3 py-2 text-sm"
                  >
                    {row.description?.trim() ? (
                      <details className="min-w-0">
                        <summary className="cursor-pointer font-medium hover:text-accent">
                          {row.title}
                        </summary>
                        <p className="mt-1 whitespace-pre-wrap text-[13px] leading-relaxed text-ink-muted">
                          {row.description}
                        </p>
                      </details>
                    ) : (
                      <span>{row.title}</span>
                    )}
                    <span className="shrink-0 tabular-nums text-ink-muted">
                      {row.weight} pts
                    </span>
                  </li>
                ))}
              </ul>
            )
          )}
          {question &&
            (createScale ||
              (scale && scale.id !== question.default_rubric)) && (
              <p className="text-xs text-ink-muted">
                This choice applies only to this run and leaves the assignment
                settings unchanged.
              </p>
            )}
        </div>
      </GradeSection>

      <FormErrors error={error} />
      <div className={actions}>
        <Button
          tone="primary"
          className="ms-auto"
          onClick={save}
          disabled={!validQuestion || !validScale || saving}
        >
          {saving ? (
            <LoaderCircle
              size={16}
              aria-hidden
              className="motion-safe:animate-spin"
            />
          ) : question && !createScale ? (
            <FilePlus2 size={16} aria-hidden />
          ) : (
            <Save size={16} aria-hidden />
          )}
          {saving
            ? "Saving…"
            : question && !createScale
              ? "Continue to solution"
              : "Save and continue"}
        </Button>
      </div>
    </fieldset>
  );
}

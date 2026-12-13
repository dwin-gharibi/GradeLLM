"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";

import { Pager, useSearchTerm } from "@/components/cohort-controls";
import { Card } from "@/components/primitives";
import { fetcher, type Paginated } from "@/lib/api";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
  Toggle,
  fieldErrors,
  useWrite,
} from "@/components/panels/form";
import { write, type AssignmentRow, type RubricRow } from "@/lib/panels";

export function SubmitForm({
  assignments,
  initialAssignmentId = "",
  nextAssignmentPage = null,
  loadingAssignments = false,
  assignmentError,
  rubrics,
  canGrade,
  canChooseLearner,
  onSubmitted,
}: {
  assignments: AssignmentRow[];
  initialAssignmentId?: string;
  nextAssignmentPage?: string | null;
  loadingAssignments?: boolean;
  assignmentError?: unknown;
  rubrics: RubricRow[];
  canGrade: boolean;
  canChooseLearner: boolean;
  onSubmitted: (message: string) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const term = useSearchTerm(query);
  const pending = query.trim() !== term;
  const browsing = Boolean(term || page > 1);
  const results = useSWR<Paginated<AssignmentRow>>(
    browsing && !pending
      ? `/assignments/?page_size=200&page=${page}&search=${encodeURIComponent(term)}`
      : null,
    fetcher,
  );
  const loading =
    pending || (browsing ? results.isLoading : loadingAssignments);
  const choices = pending
    ? []
    : browsing
      ? (results.data?.results ?? [])
      : assignments;
  const pages = browsing
    ? results.data
    : { previous: null, next: nextAssignmentPage };
  const [chosenAssignment, setAssignment] = useState<string | null>(null);
  const initial = initialAssignmentId
    ? assignments.find((row) => row.id === initialAssignmentId)
    : assignments.length === 1 && !nextAssignmentPage
      ? assignments[0]
      : undefined;
  const assignment =
    choices.find((row) => row.slug === (chosenAssignment ?? initial?.slug))
      ?.slug ?? "";
  const unavailable =
    initialAssignmentId && !initial && !loading && chosenAssignment === null;
  const [learnerName, setLearnerName] = useState("");
  const [learnerEmail, setLearnerEmail] = useState("");
  const [rubricSlug, setRubricSlug] = useState("");
  const [gradeNow, setEvaluate] = useState(true);
  const evaluate = canGrade && gradeNow;
  const [uploads, setUploads] = useState<File[]>([]);
  const [files, setFiles] = useState<Array<{ path: string; content: string }>>([
    { path: "", content: "" },
  ]);
  const { saving, error, run } = useWrite();

  const usable = files.filter(
    (file) => file.path.trim() && file.content.trim(),
  );

  const hasFiles = usable.length > 0 || uploads.length > 0;

  function changePage(next: number) {
    setAssignment("");
    setPage(next);
  }

  async function submit() {
    if (!assignment || saving) return;
    const result = await run(() =>
      write.submit(
        {
          assignment,
          learner_name: canChooseLearner ? learnerName.trim() : undefined,
          learner_email: canChooseLearner ? learnerEmail.trim() : undefined,
          source: "console",
          files: usable.map((file) => ({
            path: file.path.trim(),
            content: file.content,
          })),
          auto_evaluate: evaluate,
          rubric_slug: rubricSlug || undefined,
        },
        uploads,
      ),
    );
    if (!result) return;

    onSubmitted(
      result.evaluation?.reason ??
        `Submission received. Attempt ${result.submission.attempt} includes ${result.submission.asset_count} file${result.submission.asset_count === 1 ? "" : "s"}.`,
    );
    if (result.evaluation?.run_id) {
      router.push(`/runs/${result.evaluation.run_id}`);
    }
  }

  return (
    <Card
      title="Add a submission"
      subtitle="Upload files or enter their contents below."
    >
      <div className="space-y-4">
        <FormErrors error={error} />
        <FormErrors
          error={browsing ? results.error : assignmentError}
          title="Could not load assignments"
          action={
            page > 1 && (
              <Button onClick={() => changePage(1)}>Back to first page</Button>
            )
          }
        />
        {(nextAssignmentPage || browsing || query) && (
          <div className="flex flex-wrap items-end gap-x-5 gap-y-2">
            <label className="min-w-0 flex-[1_1_18rem] text-[13px] font-medium">
              Find an assignment
              <TextInput
                type="search"
                value={query}
                placeholder="Search by title or code"
                className="mt-1.5"
                onChange={(event) => {
                  setQuery(event.target.value);
                  changePage(1);
                }}
              />
            </label>
            {pages && !pending && (
              <Pager
                label="Assignment choices"
                page={page}
                data={pages}
                onChange={changePage}
              />
            )}
          </div>
        )}
        {unavailable && (
          <p role="status" className="text-sm text-warn">
            The linked assignment is unavailable. Check the workspace or choose
            another assignment before submitting.
          </p>
        )}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Assignment" errors={fieldErrors(error, "assignment")}>
            {(props) => (
              <SelectInput
                {...props}
                value={assignment}
                disabled={!choices.length || saving}
                onChange={(event) => setAssignment(event.target.value)}
              >
                {!assignment && (
                  <option value="" disabled>
                    {loading
                      ? "Loading assignments…"
                      : choices.length
                        ? "Choose an assignment"
                        : term
                          ? "No matching assignments"
                          : "No assignments available"}
                  </option>
                )}
                {choices.map((option) => (
                  <option key={option.id} value={option.slug}>
                    {option.title}
                    {option.slug !== option.title && " · " + option.slug}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          {canChooseLearner && (
            <>
              <Field
                label="Learner name"
                errors={fieldErrors(error, "learner_name")}
              >
                {(props) => (
                  <TextInput
                    {...props}
                    value={learnerName}
                    onChange={(event) => setLearnerName(event.target.value)}
                    placeholder="Ada Lovelace"
                  />
                )}
              </Field>
              <Field
                label="Learner email"
                errors={fieldErrors(error, "learner_email")}
              >
                {(props) => (
                  <TextInput
                    {...props}
                    type="email"
                    value={learnerEmail}
                    onChange={(event) => setLearnerEmail(event.target.value)}
                  />
                )}
              </Field>
            </>
          )}
          {canGrade && (
            <Field
              label="Rubric"
              hint="Blank uses the assignment's default."
              errors={fieldErrors(error, "rubric_slug")}
            >
              {(props) => (
                <SelectInput
                  {...props}
                  value={rubricSlug}
                  onChange={(event) => setRubricSlug(event.target.value)}
                >
                  <option value="">Assignment default</option>
                  {[...new Set(rubrics.map((rubric) => rubric.slug))].map(
                    (slug) => (
                      <option key={slug} value={slug}>
                        {slug}
                      </option>
                    ),
                  )}
                </SelectInput>
              )}
            </Field>
          )}
        </div>

        <div className="space-y-3">
          <label className="block">
            <span className="label">Upload files</span>
            <input
              type="file"
              multiple
              className="mt-1 block w-full text-sm"
              onChange={(event) =>
                setUploads(Array.from(event.target.files ?? []))
              }
            />
          </label>
          {files.map((file, index) => (
            <div key={index} className="space-y-1.5">
              <div className="flex gap-2">
                <TextInput
                  value={file.path}
                  aria-label={`Path of file ${index + 1}`}
                  placeholder="lru.py"
                  onChange={(event) =>
                    setFiles((rows) =>
                      rows.map((row, at) =>
                        at === index
                          ? { ...row, path: event.target.value }
                          : row,
                      ),
                    )
                  }
                />
                {files.length > 1 && (
                  <Button
                    onClick={() =>
                      setFiles((rows) => rows.filter((_, at) => at !== index))
                    }
                    aria-label={`Remove file ${index + 1}`}
                  >
                    Remove
                  </Button>
                )}
              </div>
              <TextArea
                rows={6}
                spellCheck={false}
                value={file.content}
                aria-label={`Contents of file ${index + 1}`}
                placeholder="Paste the file's contents"
                onChange={(event) =>
                  setFiles((rows) =>
                    rows.map((row, at) =>
                      at === index
                        ? { ...row, content: event.target.value }
                        : row,
                    ),
                  )
                }
                className="font-mono text-xs"
              />
            </div>
          ))}
          <Button
            onClick={() =>
              setFiles((rows) => [...rows, { path: "", content: "" }])
            }
          >
            Add another file
          </Button>
        </div>

        {canGrade && (
          <Toggle
            label="Grade it now"
            checked={evaluate}
            onChange={setEvaluate}
            hint="Start grading as soon as the files arrive."
          />
        )}

        <Button
          tone="primary"
          onClick={submit}
          disabled={saving || !hasFiles || !assignment}
        >
          {saving ? "Submitting…" : evaluate ? "Submit and grade" : "Submit"}
        </Button>
        {!hasFiles && (
          <p className="text-xs text-ink-muted">
            Choose a file to upload or enter a file path and its contents.
          </p>
        )}
      </div>
    </Card>
  );
}

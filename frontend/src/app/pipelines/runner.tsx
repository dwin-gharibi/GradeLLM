import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/icon";
import useSWR from "swr";
import {
  Button,
  Field,
  SelectInput,
  FormErrors,
} from "@/components/panels/form";
import { fetcher, request, type Paginated, type Run } from "@/lib/api";
import type { SubmissionRow } from "@/lib/panels";
import type { Version } from "@/lib/pipelines";

const finished = new Set(["completed", "failed", "cancelled", "needs_review"]);

export function Runner({
  version,
  blocked,
}: {
  version?: Version;
  blocked: boolean;
}) {
  const [page, setPage] = useState(1);
  const submissions = useSWR<Paginated<SubmissionRow>>(
    `/submissions/?page_size=25&page=${page}`,
    fetcher,
  );
  const [submission, select] = useState("");
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [runId, track] = useState("");
  const { data: run, error: runError } = useSWR<Run>(
    runId ? `/runs/${runId}/` : null,
    fetcher,
    {
      refreshInterval: (data) => (data && finished.has(data.status) ? 0 : 2000),
    },
  );
  const running = Boolean(
    runId && !runError && (!run || !finished.has(run.status)),
  );
  async function launch() {
    if (!version || blocked || launching || running || !submission) return;
    setLaunching(true);
    setError(null);
    try {
      const result = await request<{ run: Run }>("/runs/", {
        method: "POST",
        body: JSON.stringify({ submission, rubric: version.id }),
      });
      track(result.run.id);
    } catch (exc) {
      setError(exc);
    } finally {
      setLaunching(false);
    }
  }
  const rows = submissions.data;
  return (
    <section aria-label="Run pipeline" className="panel space-y-3 p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Icon name="runs" size={16} className="text-accent" /> Run pipeline
      </h2>
      {rows?.count === 0 ? (
        <p className="text-ink-muted">
          <Link href="/submissions" className="text-accent underline">
            Add a submission
          </Link>{" "}
          to try this pipeline on learner work.
        </p>
      ) : (
        <Field label="Submission">
          {(props) => (
            <SelectInput
              {...props}
              value={submission}
              onChange={(event) => select(event.target.value)}
            >
              <option value="">
                {rows ? "Select a submission" : "Loading…"}
              </option>
              {rows?.results.map((row) => (
                <option key={row.id} value={row.id}>
                  {[
                    row.learner?.display_name,
                    row.assets?.[0]?.path ?? row.external_ref,
                    row.id.slice(0, 8),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
      )}
      {rows && (rows.next || rows.previous) && (
        <div className="flex items-center justify-between">
          <Button
            disabled={!rows.previous}
            onClick={() => {
              select("");
              setPage(page - 1);
            }}
          >
            Previous
          </Button>
          Page {page}
          <Button
            disabled={!rows.next}
            onClick={() => {
              select("");
              setPage(page + 1);
            }}
          >
            Next
          </Button>
        </div>
      )}
      {(!version || blocked) && (
        <p className="text-xs text-ink-muted">
          Resolve any errors and save the pipeline before starting a run.
        </p>
      )}
      <Button
        className="w-full"
        tone={blocked || !version ? "quiet" : "primary"}
        disabled={blocked || !version || !submission || launching || running}
        onClick={launch}
      >
        {launching ? "Starting…" : running ? "Grading…" : "Run pipeline"}
      </Button>
      <FormErrors error={error || submissions.error || runError} />
      {runId && (
        <div className="space-y-2 border-t border-line pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span role="status" className="capitalize">
              {run?.status.replaceAll("_", " ") ?? "Queued"}
              {running && run?.progress.total
                ? ` · ${run.progress.done}/${run.progress.total}`
                : ""}
            </span>
            <Link
              className="text-accent hover:underline"
              href={`/runs/${runId}`}
            >
              View run
            </Link>
          </div>
          {running && run?.progress.total ? (
            <progress
              className="h-1.5 w-full accent-[rgb(var(--accent))]"
              aria-label="Grading progress"
              value={run.progress.done}
              max={run.progress.total}
            />
          ) : null}
          {run?.error && (
            <p role="alert" className="break-words text-bad">
              {run.error}
            </p>
          )}
          {run?.grade && (
            <div className="space-y-1 tabular-nums">
              <strong className="text-lg">
                {run.grade.total_points} / {run.grade.max_points}
              </strong>
              {run.criterion_scores.map((row) => (
                <div
                  className="flex justify-between gap-2"
                  key={row.criterion_key}
                >
                  <span className="truncate text-ink-muted">
                    {row.criterion_title}
                  </span>
                  <span className="shrink-0">
                    {row.points} / {row.max_points}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

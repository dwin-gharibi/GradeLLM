"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CodeXml,
  File,
  FileCode2,
  FileText,
  FolderOpen,
  ListTree,
} from "lucide-react";
import { FileReader } from "./reader";
import useSWR from "swr";
import { AssetDetail } from "@/components/panels/submission";
import {
  activeRun,
  useInspectorTimeline,
} from "@/components/panels/inspector-runs";
import { ErrorNote, Loading } from "@/components/primitives";
import { ApiError, fetcher, request, type Run } from "@/lib/api";
import {
  formatBytes,
  type AssetRow,
  type StepRow,
  type SubmissionRow,
} from "@/lib/panels";

interface TextPreview {
  text: string;
  truncated: boolean;
}

function Preview({
  asset,
  submission,
}: {
  asset: AssetRow;
  submission: string;
}) {
  const [data, setData] = useState<TextPreview>();
  const [error, setError] = useState<{ message: string; retryable: boolean }>();

  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    setError(undefined);
    request<TextPreview>(
      `/submissions/${submission}/assets/${asset.id}/preview/`,
      { signal: ctrl.signal, cache: "no-store" },
    )
      .then((value) => {
        if (!ctrl.signal.aborted) setData(value);
      })
      .catch((reason) => {
        if (ctrl.signal.aborted) return;
        setError(
          reason instanceof ApiError && [403, 404, 415].includes(reason.status)
            ? { message: reason.message, retryable: false }
            : { message: "Could not load this preview.", retryable: true },
        );
      });
    return () => ctrl.abort();
  }, [asset.id, submission, retry]);
  if (error)
    return (
      <div
        role="status"
        className="flex flex-col items-center gap-3 px-5 py-12 text-center text-sm text-ink-muted"
      >
        <AlertCircle size={20} aria-hidden />
        {error.message}
        {error.retryable && (
          <button
            type="button"
            className="min-h-8 font-medium text-accent underline"
            onClick={() => setRetry((n) => n + 1)}
          >
            Try again
          </button>
        )}
      </div>
    );
  if (!data) return <Loading label="Loading file preview" />;
  return (
    <FileReader
      text={data.text}
      truncated={data.truncated}
      path={asset.path}
      language={asset.language}
      description={
        (asset.language || asset.kind) + " · " + formatBytes(asset.size_bytes)
      }
    />
  );
}

function FileEvidence({ asset, run }: { asset: AssetRow; run?: Run }) {
  const live = activeRun(run);
  const timeline = useInspectorTimeline(run?.id ?? null, run);
  const steps = useSWR<StepRow[]>(
    run ? `/runs/${run.id}/steps/` : null,
    fetcher,
    { refreshInterval: live ? 5000 : 0 },
  );
  const previous = useRef<string | undefined>(undefined);
  const { mutate } = steps;
  useEffect(() => {
    if (run && !live && previous.current === run.id) void mutate();
    previous.current = live ? run?.id : undefined;
  }, [run, live, mutate]);
  if (timeline.error || steps.error)
    return (
      <ErrorNote
        error={timeline.error || steps.error}
        onRetry={() => {
          void timeline.mutate();
          void steps.mutate();
        }}
      />
    );
  if (timeline.isLoading || steps.isLoading)
    return <Loading label="Reading evidence" />;
  return (
    <div className="p-4">
      {run && (
        <p className="mb-3 text-xs text-ink-muted">
          Evidence from{" "}
          <Link
            className="font-medium text-accent hover:underline"
            href={`/runs/${run.id}`}
          >
            run {run.id.slice(0, 8)}
          </Link>
          {live && " · Grading in progress"}
        </p>
      )}
      <AssetDetail
        asset={asset}
        observations={(timeline.data ?? []).filter(
          (t) => t.asset === asset.path,
        )}
        steps={steps.data ?? []}
        showEvidence={!!run}
        grading={live}
      />
    </div>
  );
}

export function Files({
  submission,
  run,
  allowPreview,
}: {
  submission: SubmissionRow;
  run?: Run;
  allowPreview: boolean;
}) {
  const [selected, select] = useState("");
  const [evidence, showEvidence] = useState(false);
  const files = submission.assets;
  const current =
    files.find((f) => f.id === selected) ??
    files.find((f) => f.kind === "source_code" && !f.path.includes("test")) ??
    files[0];
  if (!current)
    return (
      <div className="py-12 text-center text-sm text-ink-muted">
        This submission has no files.
      </div>
    );
  return (
    <div className="grid min-w-0 md:grid-cols-[clamp(12rem,20vw,17rem)_minmax(0,1fr)]">
      <section
        aria-label="Submitted files"
        className="min-w-0 border-b border-line bg-surface-sunken p-2 md:border-b-0 md:border-e md:py-3"
      >
        <h3 className="mb-3 flex items-center gap-2 px-2 text-[13px] font-medium max-md:sr-only">
          <FolderOpen size={17} aria-hidden />
          Files <span className="text-ink-muted">{files.length}</span>
        </h3>
        <ul className="flex max-h-40 flex-wrap gap-y-0.5 overflow-auto md:block md:max-h-[60vh] md:space-y-0.5">
          {files.map((f) => {
            const Glyph =
              f.kind === "source_code"
                ? FileCode2
                : f.kind === "markdown" || f.kind === "document"
                  ? FileText
                  : File;
            return (
              <li key={f.id} className="max-w-full">
                <button
                  type="button"
                  title={f.path}
                  aria-current={current.id === f.id ? "true" : undefined}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-start text-[13px] text-ink-muted hover:bg-surface-muted aria-[current=true]:bg-surface-muted aria-[current=true]:font-medium aria-[current=true]:text-ink"
                  onClick={() => select(f.id)}
                >
                  <Glyph
                    aria-hidden
                    size={16}
                    className="hidden shrink-0 md:block"
                  />
                  <span className="min-w-0 flex-1 truncate" dir="auto">
                    {f.path}
                  </span>
                  <span className="hidden text-[11px] text-ink-faint md:inline">
                    {formatBytes(f.size_bytes)}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      <section aria-label="File viewer" className="min-w-0">
        <header className="flex min-h-12 flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2">
          <h3 className="min-w-0 text-sm font-medium" dir="auto">
            {current.path}
          </h3>
          {allowPreview && (
            <div
              role="group"
              aria-label="File view"
              className="flex flex-wrap gap-1 text-xs font-medium text-ink-muted"
            >
              <button
                type="button"
                className="inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 hover:text-ink aria-pressed:bg-surface-muted aria-pressed:text-ink"
                aria-pressed={!evidence}
                onClick={() => showEvidence(false)}
              >
                <CodeXml size={15} aria-hidden />
                Preview
              </button>
              <button
                type="button"
                className="inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 hover:text-ink aria-pressed:bg-surface-muted aria-pressed:text-ink"
                aria-pressed={evidence}
                onClick={() => showEvidence(true)}
              >
                <ListTree size={15} aria-hidden />
                {run ? "Details & evidence" : "File details"}
              </button>
            </div>
          )}
        </header>
        {evidence || !allowPreview ? (
          <FileEvidence asset={current} run={run} />
        ) : (
          <Preview
            key={`${submission.id}/${current.id}/${current.content_hash}`}
            asset={current}
            submission={submission.id}
          />
        )}
      </section>
    </div>
  );
}

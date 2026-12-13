"use client";

import { SceneHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import useSWR from "swr";
import clsx from "clsx";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  StatusPill,
  relativeTime,
} from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { useAction } from "@/lib/use-action";
import {
  fetcher,
  request,
  type Assignment,
  type Paginated,
  type Me,
} from "@/lib/api";
import { useSettingsList } from "@/lib/use-settings-list";
import { DataTransfer } from "./transfer";
import { readExport, useFileDownload } from "./download";
import type { ExportFormat } from "@/components/panels/export-dialog";

interface ExportJob {
  id: string;
  assignment: string | null;
  run_ids: string[];
  formats: string[];
  redact: boolean;
  status: string;
  error: string;
  size_bytes: number;
  item_count: number;
  contents: Array<{
    path: string;
    exporter: string;
    size_bytes: number;
    sha256: string;
  }>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  expires_at: string | null;
  duration_ms: number | null;
  download_url: string | null;
}

export default function ExportsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Exports />
    </Suspense>
  );
}

function Exports() {
  const params = useSearchParams();
  const me = useSWR<Me>("/me/", fetcher);
  if (me.error) return <ErrorNote error={me.error} />;
  if (!me.data) return <Loading />;
  const permissions = me.data.permissions ?? me.data.scopes ?? [];
  const can = (scope: string) =>
    permissions.includes("*") || permissions.includes(scope);
  return (
    <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="archive">
        <h1 className="text-2xl font-semibold tracking-tight">
          Imports and exports
        </h1>
        <p className="mt-1 text-sm text-ink-muted">
          Download workspace records or check an import before saving it.
        </p>
      </SceneHeader>
      <DataTransfer
        key={JSON.stringify([me.data.active_tenant, params.get("dataset")])}
        me={me.data}
        selected={params.get("dataset")}
      />
      {can("analytics.read") && (
        <ArchiveJobs
          key={me.data.active_tenant ?? ""}
          canCreate={
            can("run.read") && (can("rubric.read") || can("submission.write"))
          }
        />
      )}
    </div>
  );
}

function ArchiveJobs({ canCreate }: { canCreate: boolean }) {
  const params = useSearchParams();
  const highlight = params.get("job");
  const [creating, setCreating] = useState(false);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");

  const jobs = useSWR<Paginated<ExportJob>>(
    "/export-jobs/?ordering=-created_at,-id" +
      (page === 1 ? "" : "&page=" + page),
    fetcher,
    {
      refreshInterval: (latest) =>
        latest?.results?.some((job) =>
          ["pending", "running"].includes(job.status),
        )
          ? 3_000
          : 0,
    },
  );

  if (jobs.error) return <ErrorNote error={jobs.error} />;
  if (jobs.isLoading || !jobs.data) return <Loading />;

  const rows = jobs.data.results.filter((job) => {
    const expired = job.expires_at && Date.parse(job.expires_at) < Date.now();
    const matches = [job.id, job.assignment, ...job.formats]
      .join(" ")
      .toLowerCase()
      .includes(search.trim().toLowerCase());
    return (
      matches && (!status || status === (expired ? "expired" : job.status))
    );
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 pt-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">
            Assignment archives{" "}
            <span className="text-ink-muted">({jobs.data.count})</span>
          </h2>
          <p className="mt-1 text-[13px] text-ink-muted">
            {canCreate && "Create an archive of grades and evidence. "}
            Download archives before their signed links expire.
          </p>
        </div>
        {canCreate && (
          <Button tone="primary" onClick={() => setCreating(true)}>
            <Icon name="plus" size={16} />
            New export
          </Button>
        )}
      </div>

      {jobs.data.count > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-0 flex-1 basis-52">
            <Icon
              name="search"
              size={16}
              className="absolute start-3 top-2.5 text-ink-muted"
            />
            <TextInput
              aria-label="Find exports on this page"
              className="ps-9"
              type="search"
              placeholder="Find an ID or format on this page"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div>
            <SelectInput
              aria-label="Export status"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All statuses</option>
              {["ready", "pending", "running", "failed", "expired"].map(
                (value) => (
                  <option key={value} value={value}>
                    {value[0].toUpperCase() + value.slice(1)}
                  </option>
                ),
              )}
            </SelectInput>
          </div>
          <Button
            disabled={jobs.isValidating}
            onClick={() => void jobs.mutate()}
          >
            <Icon name="history" size={15} /> Refresh
          </Button>
        </div>
      )}
      <Card flush>
        {rows.length === 0 ? (
          <div className="panel">
            <Empty>
              {jobs.data.count
                ? "No matching exports on this page."
                : canCreate
                  ? "Create an export here, or open a run to download its results."
                  : "There are no assignment archives in this workspace."}
            </Empty>
          </div>
        ) : (
          <ul className="panel divide-y divide-line">
            {rows.map((job) => (
              <JobRow
                key={job.id}
                job={job}
                highlighted={job.id === highlight}
                onChanged={() => jobs.mutate()}
              />
            ))}
          </ul>
        )}
      </Card>
      {(jobs.data.previous || jobs.data.next) && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <Button
            disabled={!jobs.data.previous}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </Button>
          Page {page}
          <Button disabled={!jobs.data.next} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}

      {creating && canCreate && (
        <NewExportDialog
          open={creating}
          onClose={() => setCreating(false)}
          onCreated={() => {
            setCreating(false);
            setStatus("");
            setSearch("");
            setPage(1);
            void jobs.mutate();
          }}
        />
      )}
    </div>
  );
}

function JobRow({
  job,
  highlighted,
  onChanged,
}: {
  job: ExportJob;
  highlighted: boolean;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [details, setDetails] = useState(false);

  const expired =
    job.status === "expired" ||
    (job.expires_at !== null && new Date(job.expires_at) < new Date());

  const save = useFileDownload(
    JSON.stringify([job.id, job.status, job.size_bytes, expired]),
  );
  async function download() {
    if (busy || expired || job.status !== "ready") return;
    setBusy(true);
    try {
      const saved = await save(
        `gradellm-export-${job.id.slice(0, 8)}.zip`,
        async ({ signal }) => {
          const link = await request<{ url: string; size_bytes: number }>(
            `/export-jobs/${job.id}/link/`,
            { signal, cache: "no-store" },
          );
          if (!link.url || link.size_bytes !== job.size_bytes)
            throw new Error(
              "This archive changed. Refresh the list and try again.",
            );
          const origin = new URL(
            process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1",
            window.location.origin,
          );
          const download = new URL(link.url, origin);
          origin.pathname = download.pathname;
          origin.search = download.search;
          const response = await fetch(origin, {
            credentials: "omit",
            cache: "no-store",
            signal,
          });
          return readExport(response, "application/zip", link.size_bytes);
        },
      );
      if (saved) toast.success("Archive download started.");
    } catch (error) {
      toast.error("Could not download this archive", error);
      onChanged();
    } finally {
      setBusy(false);
    }
  }

  return (
    <li
      className={clsx(
        "p-4 [overflow-wrap:anywhere]",
        highlighted && "bg-accent-soft",
      )}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <StatusPill status={expired ? "expired" : job.status} />
        <button
          type="button"
          aria-expanded={details}
          onClick={() => setDetails(!details)}
          className="flex items-center gap-1 py-1 font-mono text-[12px] text-accent hover:underline"
        >
          <Icon name={details ? "chevron-down" : "chevron-right"} size={14} />
          {job.id.slice(0, 8)}
        </button>
        <span
          className="min-w-0 flex-1 basis-40 truncate text-[13px] text-ink"
          title={job.formats.join(", ")}
        >
          {job.formats.join(", ") || "every format"}
          {job.redact && (
            <span className="ms-2 delta bg-annotate-soft text-annotate">
              redacted
            </span>
          )}
        </span>
        <span className="text-[12px] tabular-nums text-ink-muted">
          {job.item_count} item{job.item_count === 1 ? "" : "s"}
          {job.size_bytes > 0 &&
            ` · ${(job.size_bytes / 1024 / 1024).toFixed(1)} MB`}
        </span>
        <span className="w-20 text-right text-[12px] text-ink-faint">
          {relativeTime(job.created_at)}
        </span>
        {job.status === "ready" && !expired ? (
          <Button disabled={busy} onClick={() => void download()}>
            <Icon name="exports" size={15} />
            {busy ? "Fetching…" : "Download"}
          </Button>
        ) : (
          <span className="text-[12px] text-ink-faint">
            {expired
              ? "link expired"
              : job.status === "failed"
                ? ""
                : "building…"}
          </span>
        )}
      </div>
      {details && (
        <div className="mt-3 space-y-2 rounded-xl bg-surface-muted p-3 text-[13px]">
          <p className="font-medium">
            {job.assignment
              ? "Assignment " + job.assignment
              : job.run_ids.length + " runs"}
          </p>
          <p className="text-xs text-ink-muted">
            Created {new Date(job.created_at).toLocaleString()}
            {job.expires_at &&
              " · " +
                (expired ? "Expired " : "Expires ") +
                new Date(job.expires_at).toLocaleString()}
          </p>
          <p>
            {job.redact
              ? "Learner identities redacted"
              : "Includes learner identities"}
          </p>
          {!!job.contents?.length && (
            <ul className="max-h-48 divide-y divide-line overflow-auto border-t border-line">
              {job.contents.map((item, i) => (
                <li
                  key={i}
                  className="flex items-baseline justify-between gap-3 py-2"
                >
                  <span className="font-mono text-xs">{item.path}</span>
                  <span className="shrink-0 tabular-nums text-ink-muted">
                    {(item.size_bytes / 1024).toFixed(1)} KB
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {job.error && (
        <p className="mt-2 rounded-md border border-bad/30 bg-bad-soft px-2.5 py-1.5 text-[12px] text-bad">
          {job.error}
        </p>
      )}
    </li>
  );
}

function NewExportDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const assignments = useSettingsList<Assignment>(
    open ? "/assignments/" : null,
  );
  const formats = useSWR<{ formats: ExportFormat[] }>(
    open ? "/exports/formats/" : null,
    fetcher,
  );
  const action = useAction<{ id: string }>();

  const [assignment, setAssignment] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [redact, setRedact] = useState(false);

  const available = formats.data?.formats ?? [];
  const staleAssignment =
    !!assignment &&
    !assignments.data?.results.some((row) => row.id === assignment);
  const staleFormats = chosen.some(
    (name) => !available.some((format) => format.name === name),
  );
  const blocked =
    action.busy ||
    !assignment ||
    !assignments.data ||
    !formats.data ||
    !!assignments.error ||
    !!formats.error ||
    staleAssignment ||
    staleFormats;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title="New export"
      description="Choose an assignment and the files to include. We’ll notify you when the archive is ready."
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={action.busy}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={blocked}
            onClick={() =>
              void action.run(
                () =>
                  request<{ id: string }>("/export-jobs/", {
                    method: "POST",
                    body: JSON.stringify({
                      assignment,
                      formats: chosen.length ? chosen : undefined,
                      redact,
                    }),
                  }),
                {
                  success: "Export started. Track its progress in the list.",
                  failure: "Could not start this export",
                  revalidate: [(key: string) => key.startsWith("/export-jobs")],
                  onDone: onCreated,
                },
              )
            }
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {action.busy ? "Starting…" : "Start export"}
          </button>
        </>
      }
    >
      {assignments.error || formats.error ? (
        <ErrorNote error={assignments.error ?? formats.error} />
      ) : null}
      {(staleAssignment || staleFormats) && (
        <p role="alert" className="mb-2 text-[13px] text-warn">
          {staleAssignment
            ? "Choose an available assignment."
            : "Some selected formats are unavailable. Clear the selection and choose again."}
        </p>
      )}
      <fieldset className="min-w-0" disabled={action.busy}>
        <label className="label block" htmlFor="export-assignment">
          Assignment
        </label>
        <select
          id="export-assignment"
          value={assignment}
          onChange={(event) => setAssignment(event.target.value)}
          className="mt-1.5 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-1.5 text-[13px] text-ink outline-none focus:border-accent/60 focus:shadow-glow"
        >
          <option value="">Choose one…</option>
          {staleAssignment && (
            <option value={assignment} disabled>
              Unavailable assignment
            </option>
          )}
          {(assignments.data?.results ?? []).map((row) => (
            <option key={row.id} value={row.id}>
              {row.title} · {row.slug}
            </option>
          ))}
        </select>

        <div className="mt-4 flex items-center justify-between pb-2">
          <p className="label">
            {chosen.length
              ? chosen.length + " formats selected"
              : "Default formats included"}
          </p>
          {!!chosen.length && (
            <button
              type="button"
              onClick={() => setChosen([])}
              className="text-xs font-medium text-accent hover:underline"
            >
              Clear selection
            </button>
          )}
        </div>
        <ul className="space-y-1">
          {available.map((format) => (
            <li key={format.name}>
              <label className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-[13px] hover:bg-surface-muted has-[:checked]:bg-accent-soft">
                <input
                  type="checkbox"
                  checked={chosen.includes(format.name)}
                  onChange={(event) =>
                    setChosen((current) =>
                      event.target.checked
                        ? [...current, format.name]
                        : current.filter((name) => name !== format.name),
                    )
                  }
                  className="h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
                />
                <span>{format.title}</span>
                <span className="font-mono text-[11px] text-ink-faint">
                  {format.name}
                </span>
              </label>
            </li>
          ))}
        </ul>

        <label className="mt-4 flex items-start gap-2 text-[13px] text-ink">
          <input
            type="checkbox"
            checked={redact}
            onChange={(event) => setRedact(event.target.checked)}
            className="mt-0.5 h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
          />
          <span>
            Redact learner identities
            <span className="mt-0.5 block text-[12px] text-ink-muted">
              Replace names and email addresses with consistent pseudonyms.
              Check the evidence for identifying details before sharing.
            </span>
          </span>
        </label>
      </fieldset>
    </Dialog>
  );
}

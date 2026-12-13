"use client";

import { ArrowUpRight, Download, FileDown, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextInput,
} from "@/components/panels/form";
import { ErrorNote } from "@/components/primitives";
import { Notice } from "@/components/notice";
import type { Assignment, Me } from "@/lib/api";
import { useSettingsList } from "@/lib/use-settings-list";
import { useToast } from "@/components/ui/toast";
import { allowed, datasets, type Dataset } from "./datasets";
import { readExport, useFileDownload } from "./download";
import { ImportData } from "./import-data";

export function DataTransfer({
  me,
  selected,
}: {
  me: Me;
  selected: string | null;
}) {
  const router = useRouter();
  const permissions = me.permissions ?? me.scopes ?? [];
  const can = (scope: string) =>
    permissions.includes("*") || permissions.includes(scope);
  const options = datasets.filter((item) => allowed(item, can).read);
  const dataset = selected
    ? options.find((entry) => entry.key === selected)
    : options[0];
  const canImport = dataset && allowed(dataset, can).write;
  const [mode, setMode] = useState<"export" | "import">("export");
  const [busy, setBusy] = useState(false);
  const importing = mode === "import" && canImport;
  if (!options.length)
    return (
      <Notice>Your workspace permissions do not include data transfers.</Notice>
    );
  return (
    <section
      aria-label="Data transfer"
      className="panel min-w-0 space-y-5 p-4 sm:p-5"
    >
      <div className="flex min-w-0 flex-wrap items-end justify-between gap-3">
        <div className="min-w-0 flex-1 basis-56 sm:max-w-sm">
          <Field label="Dataset">
            {(props) => (
              <SelectInput
                {...props}
                value={dataset?.key ?? ""}
                disabled={busy}
                onChange={(event) => {
                  setMode("export");
                  router.replace("/exports?dataset=" + event.target.value, {
                    scroll: false,
                  });
                }}
              >
                {!dataset && (
                  <option disabled value="">
                    Choose a dataset
                  </option>
                )}
                {options.map((entry) => (
                  <option key={entry.key} value={entry.key}>
                    {entry.title}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
        </div>
        {canImport && (
          <div
            role="group"
            aria-label="Transfer direction"
            className="inline-flex flex-wrap gap-1 rounded-lg bg-surface-sunken p-1"
          >
            {(["export", "import"] as const).map((value) => {
              const Glyph = value === "export" ? Download : Upload;
              return (
                <button
                  type="button"
                  key={value}
                  disabled={busy}
                  aria-pressed={mode === value}
                  onClick={() => setMode(value)}
                  className="inline-flex min-h-9 items-center gap-2 rounded-md border border-transparent px-3 py-1.5 text-[13px] font-medium text-ink-muted hover:text-ink aria-pressed:border-line aria-pressed:bg-surface aria-pressed:text-accent"
                >
                  <Glyph size={15} aria-hidden />{" "}
                  {value === "export" ? "Export" : "Import"}
                </button>
              );
            })}
          </div>
        )}
      </div>
      {!dataset ? (
        <Notice tone="warning">
          This dataset is unavailable to your account. Choose a dataset above.
        </Notice>
      ) : (
        <div
          key={dataset.key}
          className="min-w-0 space-y-4 border-t border-line pt-4"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 basis-64">
              <h2 className="flex items-center gap-2 text-base font-semibold">
                <dataset.icon size={18} className="text-accent" aria-hidden />
                {importing ? "Import" : "Export"} {dataset.title.toLowerCase()}
              </h2>
              <p className="mt-1 text-[13px] leading-relaxed text-ink-muted">
                {importing ? dataset.impact : dataset.description}
              </p>
            </div>
            <Link
              className="inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline"
              href={dataset.href}
            >
              {dataset.link} <ArrowUpRight size={15} aria-hidden />
            </Link>
          </div>
          {importing ? (
            <ImportData dataset={dataset} busy={busy} setBusy={setBusy} />
          ) : (
            <DownloadData
              dataset={dataset}
              busy={busy}
              setBusy={setBusy}
              listAssignments={can("rubric.read") || can("submission.write")}
            />
          )}
        </div>
      )}
    </section>
  );
}

function DownloadData({
  dataset,
  listAssignments,
  busy,
  setBusy,
}: {
  dataset: Dataset;
  listAssignments: boolean;
  busy: boolean;
  setBusy: (busy: boolean) => void;
}) {
  const [format, setFormat] = useState("csv");
  const [assignment, setAssignment] = useState<{ id?: string; slug: string }>({
    slug: "",
  });
  const [error, setError] = useState<unknown>(null);
  const assignments = useSettingsList<Assignment>(
    dataset.assignment && listAssignments ? "/assignments/" : null,
  );
  const toast = useToast();
  const listed = listAssignments && !assignments.error;
  const chosen = assignments.data?.results.find(
    (row) => row.id === assignment.id,
  );
  const stale = listed
    ? !!assignment.slug && chosen?.slug !== assignment.slug
    : !!assignment.id;
  const save = useFileDownload(
    JSON.stringify([dataset.key, assignment, format, stale]),
  );
  const blocked = busy || assignments.isLoading || stale;
  async function download() {
    if (blocked) return;
    setBusy(true);
    setError(null);
    try {
      const base = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";
      const slug = assignment.slug.trim();
      const query = slug ? "?" + new URLSearchParams({ assignment: slug }) : "";
      const path =
        base + "/exports/transfer/" + dataset.key + "/" + format + "/" + query;
      const filename =
        ["gradellm", dataset.key, slug].filter(Boolean).join("-") +
        "." +
        format;
      const saved = await save(filename, async (init) =>
        readExport(
          await fetch(path, init),
          format === "csv" ? "text/csv" : "application/" + format,
        ),
      );
      if (saved) toast.success(dataset.title + " download started.");
    } catch (cause) {
      setError(cause);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="flex min-w-0 flex-wrap items-end gap-3">
        {dataset.assignment && (
          <div className="min-w-0 flex-1 basis-56">
            <Field label="Assignment">
              {(props) =>
                listed ? (
                  <SelectInput
                    {...props}
                    disabled={busy || assignments.isLoading}
                    value={stale ? "unavailable" : (assignment.id ?? "")}
                    onChange={(event) => {
                      const item = assignments.data?.results.find(
                        (row) => row.id === event.target.value,
                      );
                      setAssignment({ id: item?.id, slug: item?.slug ?? "" });
                      setError(null);
                    }}
                  >
                    <option value="">
                      {assignments.isLoading
                        ? "Loading assignments…"
                        : "All assignments"}
                    </option>
                    {stale && (
                      <option value="unavailable" disabled>
                        {assignment.slug} (unavailable)
                      </option>
                    )}
                    {assignments.data?.results.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.title} · {item.slug}
                      </option>
                    ))}
                  </SelectInput>
                ) : (
                  <TextInput
                    {...props}
                    placeholder="Assignment slug or leave blank for all"
                    disabled={busy}
                    value={assignment.slug}
                    onChange={(event) => {
                      setAssignment({ slug: event.target.value });
                      setError(null);
                    }}
                  />
                )
              }
            </Field>
          </div>
        )}
        <div className="min-w-0 flex-1 basis-48 sm:max-w-xs">
          <Field label="Export format">
            {(props) => (
              <SelectInput
                {...props}
                value={format}
                disabled={busy}
                onChange={(event) => {
                  setFormat(event.target.value);
                  setError(null);
                }}
              >
                <option value="csv">CSV · Spreadsheet</option>
                <option value="json">JSON · Structured records</option>
                <option value="pdf">PDF · Printable summary</option>
              </SelectInput>
            )}
          </Field>
        </div>
        <Button
          tone="primary"
          className="min-h-10"
          disabled={blocked}
          onClick={download}
        >
          <FileDown size={16} aria-hidden />{" "}
          {busy ? "Preparing file…" : "Download " + format.toUpperCase()}
        </Button>
      </div>
      {stale && (
        <p role="alert" className="text-xs text-warn">
          {listed
            ? "The assignment changed. Choose it again or select All assignments."
            : "The assignment list is unavailable. Retry or enter the slug manually."}
        </p>
      )}
      {assignments.error && (
        <ErrorNote
          error={assignments.error}
          onRetry={() => void assignments.mutate()}
        />
      )}
      <p className="text-xs leading-relaxed text-ink-muted">
        {format === "pdf"
          ? "Up to 200 records per PDF."
          : "Up to 2,000 records or 8 MiB per download."}{" "}
        Check for personal details before sharing a file.
      </p>
      <FormErrors error={error} />
    </>
  );
}

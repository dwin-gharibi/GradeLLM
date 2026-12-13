"use client";

import { useMemo, useState } from "react";
import useSWR from "swr";

import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { ErrorNote } from "@/components/primitives";
import { fetcher } from "@/lib/api";
import {
  readExport,
  supportsExport,
  useFileDownload,
} from "@/app/exports/download";

export interface ExportFormat {
  name: string;
  title: string;
  version: string;
  scope: "run" | "cohort" | "evidence" | "package" | string;
  extension: string;
  media_type: string;
}

export function ExportDialog({
  open,
  onClose,
  scope,
  id,
  subject,
}: {
  open: boolean;
  onClose: () => void;
  scope: "run" | "assignment";
  id: string;
  subject: string;
}) {
  const { data, error, mutate, isValidating } = useSWR<{
    formats: ExportFormat[];
  }>(open ? "/exports/formats/" : null, fetcher);
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const save = useFileDownload(open ? `${scope}/${id}` : "");

  const formats = useMemo(() => {
    const all = data?.formats ?? [];
    return all.filter((format) => supportsExport(scope, format.scope));
  }, [data, scope]);

  async function download(format: ExportFormat) {
    setBusy(format.name);
    try {
      const base = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";
      const path =
        scope === "run"
          ? `${base}/exports/runs/${id}/${format.name}/`
          : `${base}/exports/assignments/${id}/${format.name}/`;

      const stem = subject.replace(/[^\w.-]+/g, "-").toLowerCase();
      const suffix = format.scope === "evidence" ? "-evidence" : "";
      const saved = await save(
        `${stem}${suffix}.${format.extension}`,
        async (init) => readExport(await fetch(path, init), format.media_type),
      );
      if (saved) toast.success(`${format.title} download started.`);
    } catch (caught) {
      toast.error(`Could not export ${format.title}`, caught);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Export ${subject}`}
      description={
        scope === "run"
          ? "Download this run’s report or the evidence used to grade it."
          : "Download the latest graded run for each submission in this assignment."
      }
      size="md"
    >
      {error && (
        <ErrorNote
          error={error}
          title="Could not load export formats"
          onRetry={() => void mutate()}
          retrying={isValidating}
        />
      )}
      {!data && !error && (
        <p className="text-[13px] text-ink-muted">Loading formats…</p>
      )}
      <ul className="space-y-1">
        {formats.map((format) => (
          <li key={format.name}>
            <button
              type="button"
              disabled={busy !== null || !!error}
              onClick={() => void download(format)}
              className="flex w-full items-center justify-between gap-3 rounded-md border border-line bg-surface-sunken px-3 py-2.5 text-start transition-colors hover:border-line-strong hover:bg-surface-muted disabled:opacity-50"
            >
              <span className="min-w-0">
                <span className="block text-[13px] font-medium text-ink">
                  {format.title}
                </span>
                <span className="block font-mono text-[11px] text-ink-faint">
                  {format.name} · v{format.version}
                </span>
              </span>
              <span className="shrink-0 text-[12px] font-medium text-accent">
                {busy === format.name ? "Preparing…" : `.${format.extension}`}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {data && formats.length === 0 && (
        <p className="text-[13px] text-ink-muted">
          No formats are available for this {scope}. Check the installed formats
          in Capabilities.
        </p>
      )}
    </Dialog>
  );
}

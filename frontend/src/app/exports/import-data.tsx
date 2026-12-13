"use client";

import { FileDown, FileSearch, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { mutate } from "swr";
import { Button, FormErrors } from "@/components/panels/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Notice } from "@/components/notice";
import { request, session } from "@/lib/api";
import { saveFile, type Dataset } from "./datasets";

interface ImportResult {
  valid: boolean;
  count: number;
  applied: number;
  rows: { row: number; label: string; id?: string }[];
  errors: { row: number; field: string; message: string }[];
}

const limit = 1024 * 1024;

function template(dataset: Dataset, format: "csv" | "json") {
  if (!dataset.sample) return;
  const quote = (value: string | number) =>
    '"' + String(value).replaceAll('"', '""') + '"';
  const text =
    format === "json"
      ? JSON.stringify([dataset.sample], null, 2)
      : Object.keys(dataset.sample).join(",") +
        "\r\n" +
        Object.values(dataset.sample).map(quote).join(",") +
        "\r\n";
  const type = format === "csv" ? "text/csv;charset=utf-8" : "application/json";
  saveFile(new Blob([text], { type }), dataset.key + "-template." + format);
}

function validate(file: File) {
  if (!file.size) return "This file is empty. Add at least one record.";
  if (file.size > limit)
    return "Choose a file up to 1 MiB. Split larger imports into smaller batches.";
  if (!/\.(csv|json)$/i.test(file.name)) return "Choose a CSV or JSON file.";
  return "";
}

export function ImportData({
  dataset,
  busy,
  setBusy,
}: {
  dataset: Dataset;
  busy: boolean;
  setBusy: (busy: boolean) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [file, choose] = useState<File | null>(null);
  const [checked, setChecked] = useState<{
    content: string;
    workspace: string | null;
  } | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const issue = file && validate(file);
  const ready =
    checked &&
    result?.valid &&
    result.count > 0 &&
    !result.errors.length &&
    !result.applied;
  function change(next: File | null) {
    choose(next);
    setChecked(null);
    setResult(null);
    setError(null);
  }

  async function transfer(apply: boolean) {
    if (!file || busy || issue || (apply && !ready)) return;
    setBusy(true);
    setError(null);
    const workspace = session.tenant();
    try {
      let content: string;
      if (apply && checked) {
        if (workspace !== checked.workspace)
          throw new Error(
            "The workspace changed. Check this file again before importing.",
          );
        content = checked.content;
      } else {
        setChecked(null);
        setResult(null);
        const raw = await file.arrayBuffer();
        try {
          content = new TextDecoder("utf-8", { fatal: true }).decode(raw);
        } catch {
          throw new Error("Save the file as UTF-8 and select it again.");
        }
      }
      if (session.tenant() !== workspace)
        throw new Error("Choose the file again in the intended workspace.");
      const format = file.name.toLowerCase().endsWith(".csv") ? "csv" : "json";
      const response = await request<ImportResult>(
        "/exports/transfer/" + dataset.key + "/",
        {
          method: "POST",
          body: JSON.stringify({ content, format, apply }),
        },
      );
      setResult(response);
      if (apply) {
        setChecked(null);
        if (response.applied) {
          choose(null);
          if (input.current) input.current.value = "";
          const changed =
            dataset.key === "grades"
              ? ["/runs/", "/review-queue/", "/analytics/", "/scoreboards/"]
              : ["/" + dataset.key + "/", "/assignments/", "/learners/"];
          void mutate(
            (key) =>
              typeof key === "string" &&
              changed.some((prefix) => key.startsWith(prefix)),
          );
        }
      } else if (response.valid && !response.errors.length) {
        setChecked({ content, workspace });
      }
    } catch (cause) {
      setError(cause);
      setResult(null);
      setChecked(null);
    } finally {
      setConfirming(false);
      setBusy(false);
    }
  }

  return (
    <>
      <div className="min-w-0 space-y-2 rounded-lg bg-surface-muted px-4 py-3">
        <h3 className="text-sm font-semibold">Prepare your file</h3>
        <p className="text-[13px] leading-relaxed text-ink-muted">
          {dataset.instructions} Replace the sample row with your records.
        </p>
        <div className="flex flex-wrap gap-2">
          {(["csv", "json"] as const).map((format) => (
            <Button key={format} onClick={() => template(dataset, format)}>
              <FileDown size={15} aria-hidden /> {format.toUpperCase()} template
            </Button>
          ))}
        </div>
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <label htmlFor="transfer-file" className="block text-sm font-medium">
            Import file
          </label>
          <input
            id="transfer-file"
            ref={input}
            type="file"
            accept=".csv,.json"
            disabled={busy}
            className="mt-1 block w-full min-w-0 max-w-full truncate py-1 text-[13px] text-ink-muted file:me-3 file:cursor-pointer file:rounded-md file:border file:border-line file:bg-surface file:px-3 file:py-2 file:font-medium file:text-ink"
            aria-describedby="transfer-limits"
            aria-invalid={!!issue}
            onChange={(event) => change(event.target.files?.[0] ?? null)}
          />
          <p
            id="transfer-limits"
            className="text-xs leading-relaxed text-ink-muted"
          >
            UTF-8 CSV with a header or a JSON array of objects. Up to 200 rows
            and 1 MiB.
          </p>
        </div>
        <Button
          tone={ready ? "quiet" : "primary"}
          disabled={!file || !!issue || busy}
          onClick={() => void transfer(false)}
        >
          <FileSearch size={16} aria-hidden />
          {busy && !confirming ? "Checking file…" : "Preview import"}
        </Button>
        {file && (
          <Button
            disabled={busy}
            onClick={() => {
              if (input.current) input.current.value = "";
              change(null);
            }}
          >
            Clear file
          </Button>
        )}
      </div>
      {issue && (
        <Notice tone="warning" role="alert">
          {issue}
        </Notice>
      )}
      <FormErrors error={error} />
      {result &&
        (result.applied > 0 ? (
          <Notice tone="success" title="Import complete">
            Imported {result.applied} {result.applied === 1 ? "row" : "rows"}{" "}
            into {dataset.title}.
          </Notice>
        ) : result.errors.length || !result.valid ? (
          <div className="space-y-2">
            <Notice tone="error" title="Check the file before importing">
              No records were changed. Correct these entries and select the
              updated file. Row 1 is the first data row.
            </Notice>
            <ul
              aria-label="Import errors"
              className="max-h-64 divide-y divide-line overflow-auto text-[13px]"
            >
              {result.errors.map((item, index) => (
                <li key={index} className="flex flex-wrap gap-x-2 py-2">
                  <strong className="font-medium">
                    {item.row ? "Row " + item.row : "File"} {item.field}
                  </strong>
                  <span className="min-w-0 text-ink-muted">{item.message}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : ready ? (
          <section
            aria-label="Import preview"
            className="min-w-0 space-y-3 border-t border-line pt-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">
                <span role="status">
                  {result.count} {result.count === 1 ? "row" : "rows"} ready to
                  import
                </span>
              </h3>
              <Button
                tone="primary"
                disabled={busy}
                onClick={() => setConfirming(true)}
              >
                <Upload size={15} aria-hidden /> Review and import
              </Button>
            </div>
            <ol className="max-h-64 divide-y divide-line overflow-auto text-[13px]">
              {result.rows.map((item) => (
                <li key={item.row} className="flex gap-3 py-2">
                  <span className="shrink-0 tabular-nums text-ink-muted">
                    Row {item.row}
                  </span>
                  <span className="min-w-0">{item.label}</span>
                </li>
              ))}
            </ol>
          </section>
        ) : (
          <Notice>No rows are ready to import.</Notice>
        ))}
      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={() => transfer(true)}
        busy={busy}
        title={
          "Import " +
          (result?.count ?? 0) +
          (result?.count === 1 ? " row" : " rows") +
          " into " +
          dataset.title +
          "?"
        }
        description={<p className="[overflow-wrap:anywhere]">{file?.name}</p>}
        consequence={dataset.impact}
        confirmLabel="Confirm import"
      />
    </>
  );
}

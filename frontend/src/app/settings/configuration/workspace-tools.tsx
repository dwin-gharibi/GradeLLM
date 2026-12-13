"use client";

import clsx from "clsx";
import { Download, History, Upload } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";

import { Button, FormErrors } from "@/components/panels/form";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { session } from "@/lib/api";
import {
  configuration,
  type ConfigSave,
  type ConfigVersion,
} from "@/lib/configuration";
import { useAction } from "@/lib/use-action";

const KEY = "/configuration/config/";

export function WorkspaceTools({ disabled }: { disabled: boolean }) {
  const [dialog, setDialog] = useState<"history" | "import" | null>(null);
  const close = () => setDialog(null);
  return (
    <div className="flex flex-wrap gap-2">
      <Button disabled={disabled} onClick={() => setDialog("history")}>
        <History size={15} aria-hidden /> History
      </Button>
      <Button disabled={disabled} onClick={() => setDialog("import")}>
        <Upload size={15} aria-hidden /> Import
      </Button>
      <ExportButton />
      {dialog === "history" && (
        <HistoryDialog open onClose={close} onRolledBack={close} />
      )}
      {dialog === "import" && (
        <ImportDialog open onClose={close} onImported={close} />
      )}
    </div>
  );
}

function ExportButton() {
  const toast = useToast();
  return (
    <Button
      onClick={async () => {
        try {
          const base = process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1";
          const headers = new Headers();
          const token = session.token();
          const tenant = session.tenant();
          if (token) headers.set("Authorization", `Bearer ${token}`);
          if (tenant) headers.set("X-Tenant", tenant);
          const response = await fetch(`${base}${configuration.exportUrl}`, {
            headers,
          });
          if (!response.ok)
            throw new Error(`Export failed (${response.status})`);
          const text = await response.text();
          const url = URL.createObjectURL(
            new Blob([text], { type: "application/yaml" }),
          );
          const anchor = document.createElement("a");
          anchor.href = url;
          anchor.download = "gradellm-configuration.yaml";
          document.body.appendChild(anchor);
          anchor.click();
          anchor.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1_000);
          toast.success("Exported as YAML.");
        } catch (error) {
          toast.error("Could not export the configuration", error);
        }
      }}
      title="Export saved workspace overrides as YAML"
    >
      <Download size={15} aria-hidden /> Export
    </Button>
  );
}

function HistoryDialog({
  open,
  onClose,
  onRolledBack,
}: {
  open: boolean;
  onClose: () => void;
  onRolledBack: () => void;
}) {
  const history = useSWR(open ? "/configuration/config/history/" : null, () =>
    configuration.history(),
  );
  const [comparing, setComparing] = useState<number | null>(null);
  const action = useAction<ConfigSave>();

  const diff = useSWR(
    comparing !== null && history.data?.versions?.length
      ? `/configuration/config/diff/?from=${comparing}&to=${history.data.versions[0].version}`
      : null,
    () => configuration.diff(comparing!, history.data!.versions[0].version),
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!action.busy}
      variant="sheet"
      title="Configuration history"
      description="Compare a version with the current settings. Restoring it takes effect immediately and creates a new version."
    >
      {!history.data && !history.error && (
        <p className="text-[13px] text-ink-muted">Loading…</p>
      )}
      {history.data?.versions.length === 0 && (
        <p className="text-[13px] text-ink-muted">
          This workspace still uses the deployment defaults. Saved changes will
          appear here.
        </p>
      )}
      <ul className="space-y-2 [overflow-wrap:anywhere]">
        {(history.data?.versions ?? []).map((version: ConfigVersion) => (
          <li
            key={version.version}
            className={clsx(
              "rounded-lg border px-3 py-2.5",
              version.is_active
                ? "border-accent/40 bg-accent/[0.06]"
                : "border-line",
            )}
          >
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-[13px] font-medium text-ink">
                v{version.version}
              </span>
              {version.is_active && (
                <span className="delta bg-accent/15 text-accent">current</span>
              )}
              <span className="text-[12px] text-ink-muted">
                {version.actor}
              </span>
              <span className="ms-auto text-[11.5px] text-ink-faint">
                {new Date(version.created_at).toLocaleString()}
              </span>
            </div>
            {version.reason && (
              <p className="mt-1 text-[12.5px] text-ink-muted">
                {version.reason}
              </p>
            )}
            {version.summary && (
              <p className="mt-1 font-mono text-[11.5px] text-ink-faint">
                {version.summary}
              </p>
            )}
            <div className="mt-2 flex gap-2">
              {!version.is_active && (
                <>
                  <button
                    type="button"
                    onClick={() => setComparing(version.version)}
                    className="text-[11.5px] text-accent underline-offset-2 hover:underline"
                  >
                    Compare with current
                  </button>
                  <button
                    type="button"
                    disabled={action.busy}
                    onClick={() =>
                      void action.run(
                        () =>
                          configuration.rollback(
                            version.version,
                            `Restored version ${version.version} from the console`,
                          ),
                        {
                          success: `Restored version ${version.version}.`,
                          failure: "Could not restore that version",
                          revalidate: [
                            KEY,
                            "/me/",
                            "/configuration/flags/",
                            "/configuration/config/history/",
                          ],
                          onDone: onRolledBack,
                        },
                      )
                    }
                    className="text-[11.5px] text-annotate underline-offset-2 hover:underline disabled:opacity-50"
                  >
                    Restore
                  </button>
                </>
              )}
            </div>
            {comparing === version.version && (
              <div className="mt-2 rounded-md border border-line bg-surface-sunken p-2">
                {diff.error ? (
                  <FormErrors error={diff.error} />
                ) : !diff.data ? (
                  <p className="text-[12px] text-ink-muted">Comparing…</p>
                ) : diff.data.diff.length === 0 ? (
                  <p className="text-[12px] text-ink-muted">Identical.</p>
                ) : (
                  <ul className="space-y-1">
                    {diff.data.diff.map((change, index) => (
                      <li key={index} className="font-mono text-[11.5px]">
                        <span className="text-ink-muted">{change.path}</span>{" "}
                        <span className="text-bad line-through">
                          {JSON.stringify(change.before)}
                        </span>{" "}
                        <span className="text-ok">
                          {JSON.stringify(change.after)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      {history.error && (
        <p className="text-[13px] text-bad">
          {history.error instanceof Error
            ? history.error.message
            : "Version history is unavailable."}
        </p>
      )}
    </Dialog>
  );
}

function ImportDialog({
  open,
  onClose,
  onImported,
}: {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}) {
  const [document, setDocument] = useState("");
  const [reason, setReason] = useState("");
  const action = useAction<ConfigSave>();

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title="Import configuration"
      description="Importing this YAML file replaces all workspace overrides. Export the current version first to keep a copy."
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
            disabled={
              action.busy || !document.trim() || reason.trim().length < 4
            }
            onClick={() =>
              void action.run(
                () => configuration.import(document, reason.trim()),
                {
                  success: "Workspace configuration imported.",
                  failure: "Could not import the workspace configuration",
                  revalidate: [
                    KEY,
                    "/me/",
                    "/configuration/flags/",
                    "/configuration/config/history/",
                  ],
                  onDone: onImported,
                },
              )
            }
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {action.busy ? "Importing…" : "Import"}
          </button>
        </>
      }
    >
      <FormErrors error={action.error} />
      <label className="label mb-1 block" htmlFor="import-yaml">
        Configuration YAML
      </label>
      <textarea
        id="import-yaml"
        disabled={action.busy}
        spellCheck={false}
        value={document}
        onChange={(event) => setDocument(event.target.value)}
        rows={14}
        placeholder={"quotas:\n  runs_per_minute: 30\n"}
        className="w-full rounded-md border border-line bg-surface-sunken px-2.5 py-2 font-mono text-[12px] text-ink outline-none focus:border-accent/60 focus:shadow-glow"
      />
      <label className="label mt-3 block" htmlFor="import-reason">
        Reason for change
      </label>
      <input
        id="import-reason"
        disabled={action.busy}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
        placeholder="At least 4 characters"
        className="mt-2 w-full rounded-md border border-line bg-surface-sunken px-2.5 py-1.5 text-[13px] text-ink outline-none focus:border-accent/60 focus:shadow-glow"
      />
    </Dialog>
  );
}

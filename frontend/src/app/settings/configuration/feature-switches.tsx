"use client";

import clsx from "clsx";
import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { Card } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import { configuration, type FeatureFlag } from "@/lib/configuration";

const help: Record<string, string> = {
  "governance.assignment-overrides":
    "Let assignments override workspace defaults. Turning this off suspends saved overrides until you turn it back on.",
  "governance.auto-release":
    "Allow automatic release when the grade meets your policy.",
  "governance.strict-rubric-validation":
    "Block rubrics with validation warnings, including missing evidence.",
  "governance.retention-purge":
    "Delete expired records only when purging is also enabled in data retention.",
};

export function FeatureSwitches({
  flags,
  detailed,
  enabled,
  disabled,
  refresh,
}: {
  flags: FeatureFlag[];
  detailed?: boolean;
  enabled: Record<string, boolean>;
  disabled: boolean;
  refresh: () => Promise<void>;
}) {
  const toast = useToast();
  const [saving, setSaving] = useState("");
  async function change(key: string, value?: boolean) {
    setSaving(key);
    try {
      const saved =
        value === undefined
          ? await configuration.clearFlag(key)
          : await configuration.setFlag(
              key,
              value,
              "Changed in workspace configuration",
            );
      await refresh();
      toast.success(key + " is now " + (saved.enabled ? "on." : "off."));
    } catch (error) {
      toast.error("Could not change " + key, error);
    } finally {
      setSaving("");
    }
  }
  return (
    <Card
      title="Feature flags"
      subtitle={
        disabled
          ? "Save or discard your edits before changing feature flags."
          : "These switches take effect immediately across the workspace."
      }
    >
      <ul className="divide-y divide-line border-t border-line">
        {flags.map((flag) => {
          const on = enabled[flag.key];
          const locked = Boolean(
            saving || disabled || flag.is_killed || on == null,
          );
          return (
            <li
              key={flag.key}
              className="flex flex-wrap items-center gap-3 py-4"
            >
              <div className="min-w-0 flex-1 basis-60 [overflow-wrap:anywhere]">
                <p className="text-sm font-medium capitalize text-ink">
                  {flag.key.split(".").at(-1)?.replaceAll("-", " ")}
                </p>
                <p className="mt-1 max-w-prose text-[13px] leading-relaxed text-ink-muted">
                  {help[flag.key] ?? flag.description}
                </p>
                <code
                  hidden={!detailed}
                  className="mt-1 text-[11px] text-ink-muted"
                >
                  {flag.key}
                </code>
              </div>
              {flag.is_killed ? (
                <span className="text-xs text-warn">
                  Disabled by deployment
                </span>
              ) : (
                <button
                  type="button"
                  aria-label={"Reset " + flag.key}
                  title={
                    "Restore default (" +
                    (flag.default_enabled ? "on" : "off") +
                    ")"
                  }
                  disabled={locked}
                  onClick={() => void change(flag.key)}
                  className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline disabled:opacity-60"
                >
                  <RotateCcw size={13} aria-hidden /> Reset
                </button>
              )}
              <button
                type="button"
                role="switch"
                aria-checked={Boolean(on)}
                aria-label={flag.key}
                disabled={locked}
                onClick={() => void change(flag.key, !on)}
                className="inline-flex items-center gap-2 py-2 text-[13px] font-medium disabled:opacity-60"
              >
                {saving === flag.key ? "Saving…" : on ? "On" : "Off"}
                <span
                  className={clsx(
                    "inline-flex h-6 w-10 rounded-full p-1",
                    on ? "justify-end bg-accent" : "bg-ink-muted",
                  )}
                >
                  <span className="h-4 w-4 rounded-full bg-white shadow-sm" />
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

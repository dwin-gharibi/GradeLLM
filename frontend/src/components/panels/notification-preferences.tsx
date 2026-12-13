"use client";

import clsx from "clsx";
import { useState } from "react";
import useSWR from "swr";

import { Icon } from "@/components/icon";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import { fetcher, request } from "@/lib/api";

type Channels = { in_app: boolean; push: boolean };
interface Preference extends Channels {
  event_type: string;
  severity: string;
  description: string;
  is_default: boolean;
}
interface Preferences {
  preferences: Preference[];
  events: {
    event_type: string;
    default_in_app: boolean;
    default_push: boolean;
  }[];
}
const KEY = "/notifications/preferences/";
const names: Record<string, string> = {
  "run.completed": "Run completed",
  "run.needs_review": "Grade needs review",
  "run.failed": "Run failed",
  "export.ready": "Export ready",
  "export.failed": "Export failed",
  "webhook.failing": "Webhook delivery failing",
  "tenant.spend_threshold": "Budget threshold reached",
  "judge.unavailable": "Judge unavailable",
};

export function NotificationPreferences({
  readOnly = false,
}: {
  readOnly?: boolean;
}) {
  const { data, error, mutate } = useSWR<Preferences>(KEY, fetcher);
  const [saving, setSaving] = useState("");
  const toast = useToast();

  async function save(row: Preference, patch: Partial<Channels>) {
    if (!data || saving || readOnly) return;
    const next = { ...row, ...patch };
    setSaving(row.event_type);
    try {
      await mutate(
        request<Preferences>(KEY, {
          method: "PUT",
          body: JSON.stringify({
            preferences: [
              {
                event_type: row.event_type,
                in_app: next.in_app,
                push: next.push,
              },
            ],
          }),
        }),
        {
          optimisticData: {
            ...data,
            preferences: data.preferences.map((item) =>
              item.event_type === row.event_type ? next : item,
            ),
          },
          rollbackOnError: true,
          revalidate: false,
        },
      );
    } catch (caught) {
      toast.error("Could not save this notification preference", caught);
    } finally {
      setSaving("");
    }
  }

  return (
    <Card
      title="Notifications"
      subtitle={
        readOnly
          ? "These are the workspace defaults. Sign in with a personal account to change delivery."
          : "Choose what reaches your bell and connected services. Changes save automatically."
      }
      action={
        !readOnly && (
          <span
            role="status"
            className="inline-flex items-center gap-1 text-xs text-ink-muted"
          >
            {saving ? (
              "Saving…"
            ) : data ? (
              <>
                <Icon name="check" size={14} /> Saved
              </>
            ) : null}
          </span>
        )
      }
    >
      {error && <ErrorNote error={error} />}
      {!data && !error && <Loading />}
      <ul className="divide-y divide-line border-t border-line">
        {data?.preferences.map((row) => {
          const defaults = data.events?.find(
            (event) => event.event_type === row.event_type,
          );
          return (
            <li
              key={row.event_type}
              className="flex flex-wrap items-center gap-x-6 gap-y-2 py-3"
            >
              <div className="min-w-0 flex-1 basis-72 [overflow-wrap:anywhere]">
                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <span className="text-sm font-medium text-ink">
                    {names[row.event_type] ?? row.event_type}
                  </span>
                  <span
                    className={clsx(
                      "text-xs capitalize",
                      ["critical", "error"].includes(row.severity)
                        ? "text-bad"
                        : row.severity === "warning"
                          ? "text-warn"
                          : "text-ink-muted",
                    )}
                  >
                    {row.severity}
                  </span>
                </div>
                <p className="mt-0.5 text-xs leading-relaxed text-ink-muted">
                  {row.description}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
                {(["in_app", "push"] as const).map((channel) => (
                  <label
                    key={channel}
                    className="inline-flex items-center gap-2 py-2 text-[13px] text-ink"
                  >
                    <input
                      type="checkbox"
                      aria-label={
                        channel === "in_app"
                          ? "Show " + row.event_type + " in the bell"
                          : "Send " + row.event_type + " to connectors"
                      }
                      checked={row[channel]}
                      disabled={readOnly || !!saving}
                      onChange={(event) =>
                        void save(row, { [channel]: event.target.checked })
                      }
                      className="h-4 w-4 accent-[rgb(var(--accent))]"
                    />
                    {channel === "in_app" ? "Bell" : "Connectors"}
                  </label>
                ))}
                {!readOnly && (
                  <span className="w-12 text-xs">
                    {row.is_default || !defaults ? (
                      <span className="text-ink-muted">Default</span>
                    ) : (
                      <button
                        type="button"
                        className="py-2 font-medium text-accent hover:underline"
                        aria-label={"Reset " + row.event_type + " to default"}
                        disabled={!!saving}
                        onClick={() =>
                          void save(row, {
                            in_app: defaults.default_in_app,
                            push: defaults.default_push,
                          })
                        }
                      >
                        Reset
                      </button>
                    )}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

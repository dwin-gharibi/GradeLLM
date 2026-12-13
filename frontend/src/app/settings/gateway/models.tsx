"use client";

import { useState } from "react";
import useSWR from "swr";
import clsx from "clsx";
import {
  ArrowUpRight,
  CircleAlert,
  KeyRound,
  RefreshCw,
  Search,
} from "lucide-react";
import { gateway, type Deployment } from "@/lib/gateway";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import type { LedgerFilter } from "./ledger";

type State = "ready" | "blocked" | "missing";
function status(row: Deployment): State {
  return !row.credential_present
    ? "missing"
    : row.healthy
      ? "ready"
      : "blocked";
}
function group(rows: Deployment[]) {
  const result = new Map<string, Deployment[]>();
  for (const row of rows) {
    const title =
      (row.credential_present
        ? "Active provider · "
        : "Missing credential · ") + (row.credential_env || row.provider);
    const list = result.get(title) ?? [];
    list.push(row);
    result.set(title, list);
  }
  return Array.from(result.entries()).sort(
    ([, a], [, b]) =>
      Number(b[0].credential_present) - Number(a[0].credential_present),
  );
}

export function Models({ ledger }: { ledger: (filter: LedgerFilter) => void }) {
  const health = useSWR("/gateway/health/", () => gateway.health(), {
    refreshInterval: 30000,
  });
  const [query, setQuery] = useState("");
  const [state, setState] = useState("");
  if (health.error) return <ErrorNote error={health.error} />;
  if (!health.data) return <Loading />;
  const rows = health.data.deployments;
  const count = (type: State) =>
    rows.filter((row) => status(row) === type).length;
  const filtered = rows.filter(
    (row) =>
      (!state || status(row) === state) &&
      [row.group, row.provider, row.deployment, row.model, row.credential_env]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const groups = group(filtered);
  return (
    <section>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">
            Model deployments
          </h2>
          <p className="mt-1 text-[13px] text-ink-muted">
            {count("ready")} ready · {count("blocked")} paused ·{" "}
            {count("missing")} awaiting credentials
          </p>
        </div>
        <Button
          disabled={health.isValidating}
          onClick={() => void health.mutate()}
        >
          <RefreshCw
            aria-hidden
            size={14}
            className={health.isValidating ? "animate-spin" : ""}
          />{" "}
          Refresh
        </Button>
      </div>
      <div className="my-5 flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1 basis-64">
          <Search
            aria-hidden
            size={16}
            className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
          />
          <TextInput
            type="search"
            aria-label="Search deployments"
            className="!ps-9"
            placeholder="Search model, group or provider"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div>
          <SelectInput
            aria-label="Deployment status"
            value={state}
            onChange={(e) => setState(e.target.value)}
          >
            <option value="">All deployments</option>
            <option value="ready">Ready</option>
            <option value="blocked">Paused</option>
            <option value="missing">Missing credentials</option>
          </SelectInput>
        </div>
      </div>
      {count("missing") > 0 && (!state || state === "missing") && (
        <div className="mb-4 flex items-start gap-2 text-[13px] leading-relaxed text-ink-muted">
          <KeyRound
            aria-hidden
            size={15}
            className="mt-0.5 shrink-0 text-warn"
          />
          <p>
            Ask your administrator to set the missing provider credentials in
            the server environment. Service keys only control team access.
          </p>
        </div>
      )}
      {!groups.length && (
        <p className="border-y border-line py-8 text-sm text-ink-muted">
          {rows.length
            ? "No deployments match these filters."
            : "No model deployments are configured. Ask your administrator to add a provider."}
        </p>
      )}
      <div className="divide-y divide-line border-y border-line">
        {groups.map(([key, groupRows]) => {
          const row = groupRows[0];
          const paused = groupRows.filter(
            (d) => status(d) === "blocked",
          ).length;
          const missing = !row.credential_present;
          const label = row.credential_env || row.provider;
          return (
            <details
              key={key}
              open={!missing || !!query || groups.length === 1}
              className="disclosure-row"
            >
              <summary className="flex-wrap gap-y-1">
                <span className="font-mono text-[13px] font-medium">
                  {label}
                </span>
                <span className="disclosure-note">
                  {groupRows.length}{" "}
                  {groupRows.length === 1 ? "deployment" : "deployments"}
                </span>
                <span
                  className={clsx(
                    "ms-auto text-xs font-medium",
                    missing ? "text-warn" : paused ? "text-bad" : "text-ok",
                  )}
                >
                  {missing
                    ? "Missing credential"
                    : paused
                      ? paused + " paused"
                      : "Ready"}
                </span>
              </summary>
              <ul className="divide-y divide-line border-t border-line bg-surface">
                {groupRows.map((d) => (
                  <li
                    key={d.group + ":" + d.deployment}
                    className="grid items-center gap-2 px-4 py-3 text-[13px] sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]"
                  >
                    <div>
                      <p className="font-medium">{d.model}</p>
                      <p className="mt-1 text-xs text-ink-muted">
                        {d.group} · {d.strategy.replaceAll("_", "-")}
                      </p>
                    </div>
                    <div className="text-xs tabular-nums text-ink-muted">
                      {!missing && (
                        <p
                          className={clsx(
                            "font-medium",
                            d.healthy ? "text-ok" : "text-warn",
                          )}
                        >
                          {d.quarantined
                            ? "Quarantined"
                            : d.in_cooldown
                              ? "Cooling down for " +
                                Math.ceil(d.cooldown_remaining_s) +
                                " s"
                              : "Ready"}
                        </p>
                      )}
                      {d.samples > 0 && (
                        <p>
                          {d.success_rate === null
                            ? ""
                            : Math.round(d.success_rate * 100) + "% success · "}
                          {d.samples} samples
                          {d.p95_latency_s != null &&
                            " · p95 " + d.p95_latency_s.toFixed(2) + " s"}
                        </p>
                      )}
                      {d.context_window != null && (
                        <p>{d.context_window.toLocaleString()} token context</p>
                      )}
                      {d.quarantine_reason && (
                        <p className="text-bad">{d.quarantine_reason}</p>
                      )}
                      {d.last_error && (
                        <details className="disclosure-error">
                          <summary>
                            <CircleAlert size={15} aria-hidden />
                            <span>{d.last_error.class || "Last error"}</span>
                          </summary>
                          <div className="disclosure-body">
                            <p className="whitespace-pre-wrap">
                              {d.last_error.message}
                            </p>
                            <time
                              dateTime={d.last_error.at}
                              className="mt-1 block text-xs"
                            >
                              {new Date(d.last_error.at).toLocaleString()}
                            </time>
                          </div>
                        </details>
                      )}
                    </div>
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                      onClick={() =>
                        ledger({
                          label: d.model,
                          params: { model: d.model, model_group: d.group },
                        })
                      }
                    >
                      View calls
                      <ArrowUpRight aria-hidden size={13} />
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          );
        })}
      </div>
    </section>
  );
}

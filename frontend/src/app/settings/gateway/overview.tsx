"use client";

import { useState } from "react";
import useSWR from "swr";
import {
  ChartNoAxesColumn,
  ChevronRight,
  KeyRound,
  Network,
  Info,
} from "lucide-react";
import clsx from "clsx";
import { ErrorNote, Loading } from "@/components/primitives";
import { gateway, type Forecast, type SpendSummary } from "@/lib/gateway";
import { type LedgerFilter, money } from "./ledger";

type Period = "day" | "week" | "month";
const periods = {
  day: "Today",
  week: "This week",
  month: "This month",
} as const;
const dimensions = {
  group: "By model group",
  key: "By key",
  judge: "By judge",
} as const;
type Dimension = keyof typeof dimensions;
const linkStyle =
  "inline-flex items-center gap-1.5 py-1.5 text-[13px] font-medium text-accent hover:underline";

export function Overview({
  period,
  setPeriod,
  models,
  keys,
  ledger,
}: {
  period: Period;
  setPeriod: (period: Period) => void;
  models: () => void;
  keys?: () => void;
  ledger: (filter?: LedgerFilter) => void;
}) {
  const health = useSWR("/gateway/health/", () => gateway.health(), {
    refreshInterval: 30000,
  });
  const summary = useSWR("/spend/summary/?window=" + period, () =>
    gateway.summary(period),
  );
  const forecast = useSWR<Forecast & { reliable?: boolean }>(
    "/spend/forecast/?window=" + period,
    () => gateway.forecast(period),
  );
  const ready = health.data?.deployments.filter((row) => row.healthy).length;
  const blocked = new Set(
    health.data?.deployments
      .filter((row) => !row.credential_present)
      .map((row) => row.credential_env || row.provider),
  );
  const reliable =
    forecast.data?.reliable ?? forecast.data?.confidence === "high";
  const summaryData = summary.data;
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">
          Usage &amp; spend
        </h2>
        <div
          role="group"
          aria-label="Usage period"
          className="flex items-center gap-1 rounded-lg border border-line p-1"
        >
          {(Object.keys(periods) as Period[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={period === key}
              onClick={() => setPeriod(key)}
              className="rounded-md px-2.5 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent"
            >
              {periods[key]}
            </button>
          ))}
        </div>
      </div>
      {summary.error ? (
        <ErrorNote error={summary.error} />
      ) : !summaryData ? (
        <Loading />
      ) : (
        <>
          <div className="mt-5 grid grid-cols-2 gap-y-6 border-y border-line bg-surface py-5 md:grid-cols-4">
            {[
              ["Total spend", money(summaryData.total_usd)],
              ["Model calls", summaryData.total_calls.toLocaleString()],
              ["Tokens", summaryData.total_tokens.toLocaleString()],
              [
                "Projected spend",
                reliable ? money(forecast.data?.projected_usd) : "—",
              ],
            ].map(([label, value], index) => (
              <div
                key={label}
                className={clsx(
                  "min-w-0 px-4 sm:px-6",
                  index % 2 === 1 && "border-s border-line",
                  index === 2 && "md:border-s md:border-line",
                )}
              >
                <div className="text-[13px] font-medium text-ink-muted">
                  {label}
                </div>
                <div className="mt-2 text-2xl font-semibold tracking-tight tabular-nums lg:text-[28px]">
                  {value}
                </div>
                {index === 3 && !reliable && (
                  <p className="mt-1 text-xs text-ink-muted">
                    {forecast.error
                      ? "Forecast unavailable"
                      : forecast.data
                        ? "Too few observations"
                        : "Calculating…"}
                  </p>
                )}
              </div>
            ))}
          </div>
          {forecast.data && (
            <details className="mt-2 text-xs leading-relaxed text-ink-muted">
              <summary className="w-fit cursor-pointer hover:text-ink">
                <Info
                  size={13}
                  className="me-1 inline align-text-bottom"
                  aria-hidden
                />{" "}
                How the projection works
              </summary>
              <p className="mt-2 max-w-prose">{forecast.data.basis}</p>
            </details>
          )}
          <div className="mt-7 grid min-w-0 gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(15rem,30%)]">
            <Usage
              key={period}
              data={summaryData}
              ledger={ledger}
              period={period}
            />
            <aside className="min-w-0 space-y-5 border-t border-line pt-5 lg:border-s lg:border-t-0 lg:ps-6 lg:pt-0">
              <section>
                <h3 className="flex items-center gap-2 text-[15px] font-semibold">
                  <Network size={17} aria-hidden className="text-accent" />{" "}
                  Model availability
                </h3>
                {health.error ? (
                  <ErrorNote error={health.error} />
                ) : health.data ? (
                  <>
                    <p className="mt-3 flex items-center gap-2 text-[13px] font-medium">
                      <span
                        className={clsx(
                          "size-2 rounded-full",
                          ready ? "bg-ok" : "bg-warn",
                        )}
                      />
                      {ready} of {health.data.deployments.length} deployments
                      ready
                    </p>
                    <p className="my-1 text-[13px] leading-relaxed text-ink-muted">
                      {blocked.size
                        ? blocked.size +
                          " provider credential" +
                          (blocked.size === 1 ? " is" : "s are") +
                          " missing. Check the environment variables under Models."
                        : "Health updates every 30 seconds."}
                    </p>
                  </>
                ) : (
                  <Loading />
                )}
                <button type="button" className={linkStyle} onClick={models}>
                  Inspect models
                </button>
              </section>
              {keys && (
                <section className="border-t border-line pt-5">
                  <h3 className="flex items-center gap-2 text-[15px] font-semibold">
                    <KeyRound size={17} aria-hidden className="text-accent" />{" "}
                    Service keys
                  </h3>
                  <p className="mb-1 mt-2 text-[13px] leading-relaxed text-ink-muted">
                    Set model access and spending limits for each team.
                  </p>
                  <button type="button" onClick={keys} className={linkStyle}>
                    Manage keys
                  </button>
                </section>
              )}
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

function Usage({
  data,
  ledger,
  period,
}: {
  data: SpendSummary;
  ledger: (filter?: LedgerFilter) => void;
  period: Period;
}) {
  const [dimension, setDimension] = useState<Dimension>("group");
  const [expanded, setExpanded] = useState(false);
  const rows =
    dimension === "group"
      ? data.by_model_group.map((r) => ({
          ...r,
          label: r.model_group,
          id: r.model_group,
          field: "model_group",
        }))
      : dimension === "key"
        ? data.by_key.map((r) => ({
            ...r,
            label: r.key_name,
            id: r.key_id,
            field: "key",
          }))
        : (data.by_judge ?? []).map((r) => ({
            ...r,
            label: r.judge,
            id: r.judge,
            field: "judge",
          }));
  const dates = { since: data.window_start, until: data.window_end };
  const periodName = periods[period];
  return (
    <section className="min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h3 className="text-base font-semibold">Usage breakdown</h3>
        <button
          type="button"
          className={linkStyle}
          onClick={() => ledger({ label: periodName, params: dates })}
        >
          View calls <ChartNoAxesColumn size={14} aria-hidden />
        </button>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 border-b border-line">
        {(Object.keys(dimensions) as Dimension[]).map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => {
              setDimension(key);
              setExpanded(false);
            }}
            aria-pressed={key === dimension}
            className="border-b-2 border-transparent py-2.5 text-[13px] font-medium text-ink-muted hover:text-ink aria-pressed:border-accent aria-pressed:text-accent"
          >
            {dimensions[key]}
          </button>
        ))}
      </div>
      {!rows.length ? (
        <p className="flex items-center gap-3 py-10 text-[13px] text-ink-muted">
          <ChartNoAxesColumn aria-hidden size={21} /> No usage recorded for this
          period.
        </p>
      ) : (
        <table
          className="w-full text-[13px] tabular-nums"
          aria-label={dimensions[dimension]}
        >
          <thead>
            <tr className="text-xs text-ink-muted">
              <th className="py-3 text-start font-medium">
                {dimension === "group"
                  ? "Model group"
                  : dimension === "judge"
                    ? "Judge"
                    : "Key"}
              </th>
              <th className="text-end font-medium">Calls</th>
              <th className="hidden text-end font-medium sm:table-cell">
                Tokens
              </th>
              <th className="text-end font-medium">Spend</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.slice(0, expanded ? rows.length : 6).map((row) => (
              <tr key={row.id || row.label}>
                <td className="py-3 pe-2 font-medium">
                  {row.id && row.id !== "unattributed" ? (
                    <button
                      type="button"
                      onClick={() =>
                        ledger({
                          label: row.label + " · " + periodName,
                          params: { ...dates, [row.field]: row.id! },
                        })
                      }
                      className="inline-flex items-center gap-1 text-start hover:text-accent hover:underline"
                    >
                      {row.label}
                      <ChevronRight
                        size={13}
                        aria-hidden
                        className="shrink-0 text-ink-muted"
                      />
                    </button>
                  ) : (
                    "Unassigned"
                  )}
                </td>
                <td className="ps-2 text-end text-ink-muted">
                  {row.calls.toLocaleString()}
                </td>
                <td className="hidden ps-2 text-end text-ink-muted sm:table-cell">
                  {row.tokens.toLocaleString()}
                </td>
                <td className="ps-2 text-end font-medium">
                  {money(row.cost_usd)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {rows.length > 6 && (
        <button
          type="button"
          className={linkStyle}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Show less" : "Show all " + rows.length}
        </button>
      )}
      {rows.length > 0 && (
        <p className="border-t border-line pt-3 text-xs text-ink-muted">
          Usage excludes calls refused before reaching a model.
        </p>
      )}
    </section>
  );
}

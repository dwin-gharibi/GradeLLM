"use client";

import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import useSWR, { mutate } from "swr";

import { BrandIcon } from "@/components/brand-icon";
import { ExtensionHeader, FilterChip } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import {
  fetcher,
  type Capabilities,
  type JudgeDescription,
  type Me,
  type JudgeReliabilityRow,
} from "@/lib/api";
import { PROFILE_LIST } from "@/lib/judge-profiles";
import { judgeSource } from "@/lib/judge-source";
import { Profiles } from "./profiles";

type JudgeKind = "online" | "offline" | "custom";

function judgeKind(source: string): JudgeKind {
  if (source === "Offline") return "offline";
  if (["OpenRouter", "Anthropic", "LiteLLM", "LangGraph"].includes(source))
    return "online";
  return "custom";
}

export default function JudgesPage() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const can = (key: string) =>
    permissions.includes("*") || permissions.includes(key);
  const catalogue = useSWR<{
    judges: JudgeDescription[];
    default_judges?: string[];
  }>(can("rubric.read") ? "/judges/" : null, fetcher);
  const [filter, setFilter] = useState("");
  const [kind, setKind] = useState<JudgeKind | "">("");
  const [available, setAvailable] = useState(false);
  const [media, setMedia] = useState(false);
  const [sort, setSort] = useState("samples");
  const reliability = useSWR<JudgeReliabilityRow[]>(
    can("analytics.read") ? "/analytics/judges/" : null,
    fetcher,
  );
  const capabilities = useSWR<Capabilities>("/capabilities/", fetcher);

  if (capabilities.error) return <ErrorNote error={capabilities.error} />;
  if (capabilities.isLoading || !capabilities.data) return <Loading />;

  const descriptions = new Map(
    catalogue.data?.judges.map((judge) => [judge.name, judge]),
  );
  const defaults = new Set(catalogue.data?.default_judges);
  const judges = capabilities.data.judges.map((judge) => {
    const description = descriptions.get(judge.name);
    const source = judgeSource(judge.name, description?.provider);
    return {
      ...judge,
      ...description,
      source,
      kind: judgeKind(source),
      isDefault: defaults.has(judge.name),
    };
  });
  const installed = new Map(judges.map((judge) => [judge.name, judge]));
  const online = judges.filter((judge) => judge.kind === "online");
  const configured = online.filter((judge) => judge.available).length;
  const query = filter.trim().toLowerCase();

  function matches(name: string, model: string, criterion = "") {
    const judge = installed.get(name);
    return (
      (!kind || judge?.kind === kind) &&
      (!media || judge?.native_media) &&
      (!available || judge?.available) &&
      [name, model, judge?.source, criterion]
        .join(" ")
        .toLowerCase()
        .includes(query)
    );
  }

  const rows = (Array.isArray(reliability.data) ? reliability.data : [])
    .filter((row) => matches(row.judge, row.model, row.criterion))
    .sort((a, b) =>
      sort === "samples"
        ? b.samples - a.samples
        : sort === "reliability"
          ? b.reliability - a.reliability
          : b.mean_absolute_error - a.mean_absolute_error,
    );
  const visible = judges
    .filter((judge) => matches(judge.name, judge.model))
    .sort(
      (a, b) =>
        Number(b.available) - Number(a.available) ||
        Number(b.isDefault) - Number(a.isDefault) ||
        a.source.localeCompare(b.source) ||
        a.name.localeCompare(b.name),
    );

  return (
    <div className="space-y-6">
      <ExtensionHeader
        scene="judge"
        title="Judges"
        actions={
          <>
            {can("run.execute") && can("rubric.read") && (
              <Link
                className="inline-flex items-center gap-2 rounded-lg bg-accent px-3 py-2 text-white"
                href="/judge"
              >
                <Icon name="judge" size={15} /> Judge anything
              </Link>
            )}
            <Button
              disabled={
                capabilities.isValidating ||
                catalogue.isValidating ||
                reliability.isValidating
              }
              onClick={() => {
                void capabilities.mutate();
                void catalogue.mutate();
                void reliability.mutate();
                if (can("rubric.read"))
                  void mutate(
                    (key) =>
                      typeof key === "string" && key.startsWith(PROFILE_LIST),
                  );
              }}
            >
              <Icon name="history" size={15} /> Refresh
            </Button>
          </>
        }
      >
        Choose an online model for feedback or use the offline heuristic to
        check the grading workflow. Save instructions in a judge profile.
      </ExtensionHeader>

      {me.error && <ErrorNote error={me.error} />}
      {can("rubric.read") && (
        <Profiles
          judges={catalogue.data?.judges}
          catalogError={catalogue.error}
          canEdit={can("rubric.write")}
          canUse={can("run.execute")}
        />
      )}

      <Card
        title="Installed judges"
        subtitle={
          configured ? (
            <>
              <strong className="font-medium text-ink">
                {configured} of {online.length} online{" "}
                {online.length === 1 ? "judge" : "judges"} configured.
              </strong>{" "}
              Availability reflects server settings. Try a sample to confirm
              access. Provider charges may apply.
            </>
          ) : (
            <>
              <strong className="font-medium text-ink">
                No online judges configured.
              </strong>{" "}
              Ask your administrator to set up provider credentials on the
              server, then refresh.
            </>
          )
        }
        action={
          <Link
            className="inline-flex min-h-9 items-center gap-2 text-[13px] font-medium text-accent hover:underline"
            href={
              can("analytics.read")
                ? "/settings/gateway#models"
                : "/docs/gateway#models"
            }
          >
            <Icon name="gateway" size={15} />
            {can("analytics.read") ? "Model gateway" : "Provider setup guide"}
          </Link>
        }
      >
        {defaults.size > 0 && (
          <p className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[13px]">
            <span className="font-medium">Workspace default panel</span>
            <span className="min-w-0 text-ink-muted">
              {Array.from(defaults).join(", ")}
            </span>
          </p>
        )}
        <div className="mb-4 flex flex-wrap gap-2">
          <div className="relative min-w-0 flex-[1_1_260px]">
            <Icon
              name="search"
              className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
              size={16}
            />
            <TextInput
              className="!ps-9"
              type="search"
              aria-label="Search judges"
              placeholder="Judge, model or provider"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </div>
          <FilterChip
            active={kind === "online"}
            onClick={() => setKind(kind === "online" ? "" : "online")}
          >
            Online models
          </FilterChip>
          <FilterChip
            active={kind === "offline"}
            onClick={() => setKind(kind === "offline" ? "" : "offline")}
          >
            Offline
          </FilterChip>
          <FilterChip
            active={available}
            onClick={() => setAvailable(!available)}
          >
            Available only
          </FilterChip>
          {catalogue.data && (
            <FilterChip active={media} onClick={() => setMedia(!media)}>
              Multimedia
            </FilterChip>
          )}
        </div>
        {catalogue.error && <ErrorNote error={catalogue.error} />}
        {visible.length > 0 && (
          <span role="status" className="sr-only">
            Showing {visible.length} of {judges.length} judges
          </span>
        )}
        {visible.length === 0 && (
          <p role="status" className="py-5 text-center text-sm text-ink-muted">
            {judges.length ? (
              <>
                No judges match.{" "}
                <button
                  type="button"
                  className="font-medium text-accent hover:underline"
                  onClick={() => {
                    setFilter("");
                    setKind("");
                    setMedia(false);
                    setAvailable(false);
                  }}
                >
                  Clear filters
                </button>
              </>
            ) : (
              "No judges are configured for this workspace."
            )}
          </p>
        )}
        <ul
          aria-label="Installed judges"
          className="divide-y divide-line border-t border-line text-xs text-ink-muted"
        >
          {visible.map((judge) => (
            <li
              key={judge.name}
              className="grid min-w-0 gap-x-4 gap-y-2 py-3 last:pb-0 [overflow-wrap:anywhere] md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,0.8fr)] md:items-center"
            >
              <div className="flex min-w-0 items-center gap-3">
                <BrandIcon name={judge.name} category="JUDGE" size={36} />
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <h3 className="text-sm font-semibold text-ink">
                      {judge.name}
                    </h3>
                    {judge.isDefault && (
                      <span className="font-medium text-accent">Default</span>
                    )}
                  </div>
                  <p className="mt-1">
                    {judge.kind === "online" && "Online · "}
                    {judge.source} · v{judge.version}
                  </p>
                </div>
              </div>
              <div className="min-w-0 ps-12 md:ps-0">
                <code className="text-ink">{judge.model}</code>
                {judge.kind === "offline" ? (
                  <p className="mt-1">
                    Local rules check measured signals only. No language model.
                  </p>
                ) : descriptions.has(judge.name) ? (
                  <p className="mt-1">
                    {judge.native_media
                      ? judge.native_media_kinds?.length
                        ? "Text, " + judge.native_media_kinds.join(", ")
                        : "Multimedia"
                      : "Text only"}
                    {judge.costs_money && " · Metered"}
                  </p>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 ps-12 md:ps-0">
                <span
                  className={clsx(
                    "inline-flex items-center gap-1.5 font-medium",
                    judge.available && "text-ok",
                  )}
                >
                  <span
                    aria-hidden
                    className="h-1.5 w-1.5 rounded-full bg-current"
                  />
                  {judge.available ? "Available" : "Unavailable"}
                </span>
                {!judge.available && judge.reason && (
                  <p className="basis-full">{judge.reason}</p>
                )}
                {judge.available &&
                  descriptions.has(judge.name) &&
                  can("run.execute") && (
                    <Link
                      className="inline-flex min-h-9 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
                      href={"/judge?judge=" + encodeURIComponent(judge.name)}
                      aria-label={"Try " + judge.name}
                    >
                      Try
                      <Icon name="chevron-right" size={14} />
                    </Link>
                  )}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      {can("analytics.read") && (
        <Card
          title="Reliability"
          subtitle="Compare scores by judge and criterion. A lower mean absolute error (MAE) means closer agreement with instructors."
          action={
            <SelectInput
              aria-label="Order reliability records"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="samples">Most samples</option>
              <option value="reliability">Highest reliability</option>
              <option value="error">Largest error</option>
            </SelectInput>
          }
        >
          {reliability.error ? (
            <ErrorNote error={reliability.error} />
          ) : reliability.isLoading ? (
            <Loading />
          ) : rows.length === 0 ? (
            <p className="py-6 text-center text-sm text-ink-faint">
              {reliability.data?.length
                ? "No reliability records match these filters."
                : "Reliability data appears after instructors correct grades."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[38rem] text-sm">
                <thead>
                  <tr className="border-b border-line text-xs text-ink-muted">
                    <th scope="col" className="py-2 text-start font-medium">
                      Judge
                    </th>
                    <th scope="col" className="py-2 text-start font-medium">
                      Criterion
                    </th>
                    <th scope="col" className="py-2 text-end font-medium">
                      Samples
                    </th>
                    <th scope="col" className="py-2 text-end font-medium">
                      Reliability
                    </th>
                    <th scope="col" className="py-2 text-end font-medium">
                      Tendency
                    </th>
                    <th scope="col" className="py-2 text-end font-medium">
                      MAE
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr
                      key={`${row.judge}-${row.model}-${row.criterion}`}
                      className="border-b border-line/60 last:border-0"
                    >
                      <td className="py-2">
                        {row.judge}
                        <span className="block text-xs text-ink-muted">
                          {row.model}
                        </span>
                      </td>
                      <td className="py-2 font-mono text-xs text-ink-muted">
                        {row.criterion}
                      </td>
                      <td className="py-2 text-end tabular-nums">
                        {row.samples}
                      </td>
                      <td className="py-2 text-end tabular-nums">
                        {(row.reliability * 100).toFixed(0)}%
                      </td>
                      <td className="py-2 text-end">
                        <span
                          className={clsx(
                            "rounded-md px-1.5 py-0.5 text-[11px]",
                            row.tendency === "calibrated"
                              ? "bg-ok-soft text-ok"
                              : "bg-warn-soft text-warn",
                          )}
                        >
                          {row.tendency}
                        </span>
                      </td>
                      <td className="py-2 text-end tabular-nums text-ink-muted">
                        {row.mean_absolute_error.toFixed(3)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

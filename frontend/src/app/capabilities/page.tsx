"use client";

import useSWR from "swr";
import clsx from "clsx";
import { Suspense, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { BrandIcon } from "@/components/brand-icon";
import { ExtensionHeader } from "@/components/extension-header";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import {
  connectorSummary,
  featuredFirst,
  matchesPlatform,
} from "@/components/panels/connector-catalog";
import {
  ArrowUpRight,
  CircleCheck,
  CirclePause,
  Plus,
  Search,
  SearchX,
} from "lucide-react";

import {
  fetcher,
  session,
  type Me,
  type Capabilities,
  type JudgeDescription,
  type ProviderStatus,
} from "@/lib/api";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { WorkerDirectory } from "./worker-directory";

const ConnectionEditor = dynamic(
  () =>
    import("@/components/panels/connection-editor").then(
      (m) => m.ConnectionEditor,
    ),
  { loading: () => <Loading label="Opening connection settings" /> },
);

export default function CapabilitiesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <CapabilitiesView />
    </Suspense>
  );
}
function CapabilitiesView() {
  const params = useSearchParams();
  const connectors = params.get("section") === "integrations";
  const initialQuery = params.get("q") ?? "";
  const { data, error, isLoading, isValidating, mutate } = useSWR<Capabilities>(
    "/capabilities/",
    fetcher,
  );

  if (error && !data)
    return (
      <ErrorNote
        title={
          connectors
            ? "Couldn’t load integrations"
            : "Couldn’t load capabilities"
        }
        error={error}
        onRetry={() => void mutate()}
        retrying={isValidating}
      />
    );
  if (isLoading || !data) return <Loading />;

  return (
    <div
      className={clsx(
        "mx-auto max-w-[1240px] space-y-5 [overflow-wrap:anywhere]",
        !session.isSignedIn() && "p-4 sm:p-7",
      )}
    >
      <ExtensionHeader
        scene={connectors ? "connect" : "build"}
        title={connectors ? "Integration directory" : "Capabilities"}
        actions={
          <>
            <Link
              href={session.isSignedIn() ? "/integrations" : "/"}
              className="text-accent hover:underline"
            >
              {session.isSignedIn() ? "My connections" : "GradeLLM home"}
            </Link>
            <Link
              className="ms-2 text-accent hover:underline"
              href={
                connectors
                  ? "/capabilities"
                  : "/capabilities?section=integrations"
              }
            >
              {connectors ? "View capabilities" : "Explore integrations"}
            </Link>
          </>
        }
      >
        {connectors
          ? "Find a service to collect submissions, publish grades or send alerts."
          : "See which tests, AI judges and media tools are available here."}
      </ExtensionHeader>
      {!connectors && (
        <>
          <div className="grid gap-4 lg:grid-cols-3">
            <ProviderCard title="OCR" providers={data.ocr} />
            <ProviderCard title="Speech to text" providers={data.stt} />
            <ProviderCard title="Text to speech" providers={data.tts} />
          </div>

          <JudgeDirectory judges={data.judges} />

          <WorkerDirectory workers={data.workers} />
        </>
      )}
      <IntegrationDirectory
        key={initialQuery}
        initialQuery={initialQuery}
        platforms={data.connectors}
      />
    </div>
  );
}

function JudgeDirectory({ judges }: { judges: Capabilities["judges"] }) {
  const { data: me } = useSWR<Me>(
    session.isSignedIn() ? "/me/" : null,
    fetcher,
  );
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  const catalogue = useSWR<{ judges: JudgeDescription[] }>(
    can("rubric.read") ? "/judges/" : null,
    fetcher,
  );
  const [query, search] = useState("");
  const term = query.trim().toLowerCase();
  const descriptions = new Map(
    catalogue.data?.judges.map((item) => [item.name, item]),
  );
  const available = judges.filter((item) => item.available);
  const matches = (judge: Capabilities["judges"][number]) => {
    const detail = descriptions.get(judge.name);
    return [
      judge.name,
      judge.model,
      detail?.provider,
      detail ? (detail.native_media ? "multimedia" : "text") : "",
    ]
      .join(" ")
      .toLowerCase()
      .includes(term);
  };
  const ready = available.filter(matches);
  const unavailable = judges.filter((item) => !item.available && matches(item));

  function list(items: Capabilities["judges"]) {
    return (
      <ul className="grid min-w-0 items-start gap-x-7 md:grid-cols-2">
        {items.map((judge) => {
          const info = descriptions.get(judge.name);
          return (
            <li
              key={judge.name}
              className="flex min-w-0 items-start gap-3 border-t border-line py-3"
            >
              <BrandIcon name={judge.name} category="JUDGE" size={34} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-semibold text-sm">{judge.name}</span>
                  <span className="text-xs text-ink-muted">
                    v{judge.version}
                  </span>
                  <span className="sr-only">
                    {judge.available ? "available" : "unavailable"}
                  </span>
                </div>
                <p className="mt-0.5 font-mono text-[12px] text-ink-muted">
                  {judge.model}
                </p>
                {info && (
                  <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                    {!judge.available && info.reason
                      ? info.reason
                      : [
                          info.native_media ? "Multimedia" : "Text",
                          info.costs_money ? "Metered" : "No usage fee",
                        ].join(" · ")}
                  </p>
                )}
              </div>
              {judge.available && can("rubric.read") && can("run.execute") && (
                <Link
                  className="inline-flex min-h-9 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
                  aria-label={"Try " + judge.name}
                  href={"/judge?judge=" + encodeURIComponent(judge.name)}
                >
                  Try <ArrowUpRight size={15} aria-hidden />
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <Card
      title="Judges"
      subtitle={
        available.length +
        " of " +
        judges.length +
        " installed judges available"
      }
      action={
        <div className="flex flex-wrap items-center gap-3">
          {can("rubric.read") && (
            <Link
              className="text-[13px] font-medium text-accent hover:underline"
              href="/judges"
            >
              Judge profiles
            </Link>
          )}
          {can("rubric.read") && can("rubric.write") && (
            <Link
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-[13px] font-medium text-white"
              href="/judges?new=1"
            >
              <Plus size={15} aria-hidden /> Add judge
            </Link>
          )}
        </div>
      }
    >
      <div className="relative min-w-0">
        <Search
          size={16}
          aria-hidden
          className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
        />
        <TextInput
          type="search"
          className="ps-9"
          aria-label="Search judges"
          placeholder="Search judges or models"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      {ready.length > 0 && (
        <>
          <h3 className="flex items-center gap-2 py-3 text-[13px] font-medium">
            <CircleCheck className="text-ok" size={16} aria-hidden />
            Available · {ready.length}
          </h3>
          {list(ready)}
        </>
      )}
      {!ready.length && !unavailable.length && (
        <p role="status" className="py-4 text-sm text-ink-muted">
          {term
            ? "No judges match. Try another name or clear the search."
            : "No judges are installed."}
        </p>
      )}
      {unavailable.length > 0 && (
        <details
          key={term || " "}
          open={!!term}
          className="mt-2 border-t border-line"
        >
          <summary className="cursor-pointer py-3 text-[13px] font-medium">
            <CirclePause size={16} aria-hidden className="text-ink-muted" />
            Unavailable · {unavailable.length}
          </summary>
          <div className="disclosure-body">
            {can("analytics.read") && (
              <p className="mb-3 text-[13px] text-ink-muted">
                Check credentials and deployment status in{" "}
                <Link
                  className="font-medium text-accent hover:underline"
                  href="/settings/gateway#models"
                >
                  Model gateway
                </Link>
                .
              </p>
            )}
            {list(unavailable)}
          </div>
        </details>
      )}
    </Card>
  );
}

const PAGE_SIZE = 24;

function IntegrationDirectory({
  initialQuery,
  platforms,
}: {
  initialQuery: string;
  platforms: Capabilities["connectors"];
}) {
  const [query, setQuery] = useState(initialQuery);
  const [direction, setDirection] = useState("all");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const router = useRouter();
  const { data: me } = useSWR<Me>(
    session.isSignedIn() ? "/me/" : null,
    fetcher,
  );
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const canConnect =
    permissions.includes("*") || permissions.includes("integration.manage");
  const [adding, setAdding] = useState<string | null>(null);
  const matching = platforms
    .filter((item) => {
      if (direction === "in" && !item.is_source) return false;
      if (direction === "out" && !item.is_sink) return false;
      if (direction === "webhook" && !item.supports_webhook) return false;
      return matchesPlatform(item, query);
    })
    .sort(featuredFirst);

  function clearFilters() {
    setQuery("");
    setDirection("all");
    setLimit(PAGE_SIZE);
  }

  return (
    <Card
      title="Integrations"
      action={
        <span role="status" className="text-[13px] tabular-nums text-ink-muted">
          {matching.length} found
        </span>
      }
    >
      <div className="mb-3 grid min-w-0 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,13rem)_auto]">
        <div className="relative min-w-0">
          <Search
            aria-hidden
            size={16}
            className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
          />
          <TextInput
            type="search"
            aria-label="Search platforms"
            placeholder="Find a platform"
            className="ps-9"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setLimit(PAGE_SIZE);
            }}
          />
        </div>
        <SelectInput
          value={direction}
          aria-label="Connector direction"
          onChange={(e) => {
            setDirection(e.target.value);
            setLimit(PAGE_SIZE);
          }}
        >
          <option value="all">All connectors</option>
          <option value="in">Import submissions</option>
          <option value="out">Send results</option>
          <option value="webhook">Receive webhooks</option>
        </SelectInput>
        {(query || direction !== "all") && (
          <button
            type="button"
            onClick={clearFilters}
            className="min-h-9 px-2 text-[13px] font-medium text-accent hover:underline"
          >
            Clear filters
          </button>
        )}
      </div>
      {!matching.length ? (
        <div className="flex flex-col items-center gap-2 py-8 text-center text-[13px] text-ink-muted">
          <SearchX size={22} aria-hidden />
          <p>No connectors found. Try another platform or filter.</p>
        </div>
      ) : (
        <ul className="grid min-w-0 gap-x-6 sm:grid-cols-2 xl:grid-cols-3">
          {matching.slice(0, limit).map((connector) => (
            <li
              key={connector.name}
              className="relative flex min-w-0 items-center gap-3 border-t border-line py-3"
            >
              <BrandIcon
                name={connector.name}
                category={connector.is_source ? "Source" : "Destination"}
                size={34}
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">{connector.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-ink-muted">
                  {connectorSummary(connector)}
                </p>
              </div>
              {canConnect && (
                <button
                  type="button"
                  className="grid size-8 shrink-0 place-items-center rounded-md text-ink-muted hover:bg-surface-muted hover:text-accent focus-visible:text-accent"
                  title={"Connect " + connector.title}
                  aria-label={"Connect " + connector.title}
                  aria-haspopup="dialog"
                  onClick={() => setAdding(connector.name)}
                >
                  <Plus size={17} aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {matching.length > limit && (
        <div className="flex flex-wrap items-center justify-center gap-3 border-t border-line pt-4">
          <Button onClick={() => setLimit(limit + PAGE_SIZE)}>
            Show {Math.min(PAGE_SIZE, matching.length - limit)} more
          </Button>
          <span className="text-xs tabular-nums text-ink-muted">
            {limit} of {matching.length} shown
          </span>
        </div>
      )}
      {canConnect && adding && (
        <ConnectionEditor
          open
          initialConnector={adding}
          onClose={() => setAdding(null)}
          onSaved={() => router.push("/integrations")}
        />
      )}
    </Card>
  );
}

function ProviderCard({
  title,
  providers,
}: {
  title: string;
  providers: ProviderStatus[];
}) {
  return (
    <Card title={title}>
      {providers.length === 0 ? (
        <p className="text-sm text-ink-faint">None registered.</p>
      ) : (
        <ul className="space-y-2">
          {providers.map((provider) => (
            <li key={provider.name} className="text-sm">
              <div className="flex items-center gap-2">
                <span
                  aria-hidden
                  className={clsx(
                    "h-2 w-2 shrink-0 rounded-md",
                    provider.available ? "bg-ok" : "bg-line-strong",
                  )}
                />
                <span className="font-medium">{provider.name}</span>
                {provider.handwriting && (
                  <span className="rounded-md bg-accent-soft px-1.5 py-0.5 text-[10px] uppercase text-accent">
                    handwriting
                  </span>
                )}
                <span className="sr-only">
                  {provider.available ? "available" : "unavailable"}
                </span>
              </div>
              {!provider.available && provider.reason && (
                <p className="ms-4 mt-0.5 text-xs text-ink-faint">
                  {provider.reason}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

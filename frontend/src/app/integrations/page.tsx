"use client";
import Link from "next/link";
import {
  ConnectionPaths,
  SubmissionExample,
} from "@/components/panels/connection-paths";
import dynamic from "next/dynamic";
import { BrandIcon } from "@/components/brand-icon";
import { Icon } from "@/components/icon";

import { Suspense, useEffect, useState } from "react";
import { ExtensionHeader, FilterChip } from "@/components/extension-header";
const ConnectorCatalog = dynamic(
  () =>
    import("@/components/panels/connector-catalog").then(
      (m) => m.ConnectorCatalog,
    ),
  { loading: () => <Loading /> },
);
import { useSearchParams, useRouter } from "next/navigation";
import useSWR, { mutate } from "swr";
import clsx from "clsx";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  relativeTime,
} from "@/components/primitives";
const ConnectionEditor = dynamic(
  () =>
    import("@/components/panels/connection-editor").then(
      (m) => m.ConnectionEditor,
    ),
  { loading: () => <Loading /> },
);
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import { useToast } from "@/components/ui/toast";
import {
  api,
  ApiError,
  fetcher,
  type Connection,
  type ConnectorDescription,
  type Me,
  type Paginated,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";

interface Activity {
  syncs: Array<{
    id: string;
    direction: string;
    event: string;
    succeeded: boolean;
    items: number;
    detail: string;
    duration_ms: number;
    created_at: string;
  }>;
  deliveries: Array<{
    id: string;
    connector: string;
    event: string;
    status: string;
    reason_code: string;
    reason: string;
    http_status: number;
    signature_scheme: string;
    body_bytes: number;
    ingested: number;
    duration_ms: number;
    created_at: string;
  }>;
}

export default function IntegrationsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Integrations />
    </Suspense>
  );
}

function Integrations() {
  const params = useSearchParams();
  const highlight = params.get("connection");
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const canManage =
    permissions.includes("*") || permissions.includes("integration.manage");
  const [adding, setAdding] = useState<string | null>(null);
  const router = useRouter();
  const catalog = params.get("view") === "catalog";
  const requested = catalog ? params.get("connector")?.trim() || null : null;
  const task = requested ? null : params.get("task");
  const connectors = useSWR<{ connectors: ConnectorDescription[] }>(
    "/connectors/",
    fetcher,
  );
  const selected = connectors.data?.connectors.find(
    (item) => item.name === requested,
  );
  function showCatalog() {
    router.replace("/integrations?view=catalog", { scroll: false });
  }
  function showConnections() {
    router.replace("/integrations", { scroll: false });
  }
  const [search, setSearch] = useState("");
  const [state, setState] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  const paramsList = new URLSearchParams({ page: String(page) });
  if (query) paramsList.set("search", query);
  if (state) paramsList.set("state", state);
  const { data, error, isLoading } = useSWR<Paginated<Connection>>(
    `/connections/?${paramsList}`,
    fetcher,
    {
      refreshInterval: 30_000,
      keepPreviousData: true,
      onError: (err: unknown) => {
        if (page > 1 && err instanceof ApiError && err.status === 404) {
          setPage(1);
        }
      },
    },
  );

  if (error) return <ErrorNote error={error} />;
  if (!data) return <Loading />;

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene="connect"
        title="Integrations"
        actions={
          canManage ? (
            <Button
              tone="primary"
              onClick={() => setAdding(selected?.name ?? "")}
              disabled={!!requested && !selected}
            >
              <Icon name="plus" size={16} /> Add connection
            </Button>
          ) : undefined
        }
      >
        Import submissions, publish grades and trigger workflows. Choose which
        events to share with each destination.
      </ExtensionHeader>
      {!catalog && <ConnectionPaths />}
      <div className="flex flex-wrap gap-2">
        <FilterChip active={!catalog} onClick={showConnections}>
          <Icon name="connections" size={16} className="me-1 inline" />{" "}
          Connections · {data.count}
        </FilterChip>
        <FilterChip active={catalog} onClick={showCatalog}>
          <Icon name="plugins" size={16} className="me-1 inline" /> Catalog
          {connectors.data && " · " + connectors.data.connectors.length}
        </FilterChip>
      </div>
      {catalog ? (
        connectors.error ? (
          <ErrorNote error={connectors.error} />
        ) : connectors.data ? (
          <>
            {task === "import" && <SubmissionExample />}
            <ConnectorCatalog
              key={task}
              task={task}
              requested={requested}
              onClearRequest={showCatalog}
              items={connectors.data.connectors}
              onChoose={canManage ? setAdding : undefined}
            />
          </>
        ) : (
          <Loading />
        )
      ) : (
        <>
          <SubmissionExample />
          <div className="flex flex-wrap gap-2">
            <div className="relative min-w-0 flex-1 basis-60">
              <Icon
                name="search"
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
                size={16}
              />
              <TextInput
                aria-label="Search connections"
                type="search"
                placeholder="Find a label or connector"
                maxLength={100}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className="ps-9"
              />
            </div>
            <div className="min-w-0">
              <SelectInput
                value={state}
                aria-label="Connection status"
                onChange={(event) => {
                  setState(event.target.value);
                  setPage(1);
                }}
              >
                <option value="">All connections</option>
                <option value="active">Active</option>
                <option value="paused">Paused</option>
                <option value="failing">Recent failures</option>
              </SelectInput>
            </div>
            {(search || state) && (
              <Button
                onClick={() => {
                  setSearch("");
                  setQuery("");
                  setState("");
                  setPage(1);
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
          {data.results.length === 0 ? (
            <Card>
              <Empty>
                {query || state
                  ? state
                    ? "No connections match these filters."
                    : "No connections match your search."
                  : "No connections are configured yet."}
                {!query && !state && (
                  <button
                    type="button"
                    className="ms-2 font-medium text-accent underline"
                    onClick={showCatalog}
                  >
                    Browse the catalog
                  </button>
                )}
              </Empty>
            </Card>
          ) : (
            <div className="space-y-3">
              {data.results.map((connection) => (
                <ConnectionCard
                  key={connection.id}
                  connection={connection}
                  canManage={canManage}
                  startOpen={connection.id === highlight}
                />
              ))}
            </div>
          )}

          {(data.previous || data.next) && (
            <nav
              aria-label="Connection pages"
              className="flex flex-wrap items-center justify-center gap-3"
            >
              <Button
                disabled={!data.previous || isLoading}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </Button>
              <span role="status" className="text-sm">
                Page {page}
              </span>
              <Button
                disabled={!data.next || isLoading}
                onClick={() => setPage(page + 1)}
              >
                Next
              </Button>
            </nav>
          )}
        </>
      )}
      {adding !== null && (
        <ConnectionEditor
          open
          initialConnector={adding ?? ""}
          onClose={() => setAdding(null)}
          onSaved={() => {
            setState("");
            setSearch("");
            setQuery("");
            setPage(1);
            showConnections();
          }}
        />
      )}
    </div>
  );
}

function ConnectionCard({
  connection,
  canManage,
  startOpen,
}: {
  connection: Connection;
  canManage: boolean;
  startOpen: boolean;
}) {
  const [open, setOpen] = useState(startOpen);
  const [testing, setTesting] = useState(false);
  const [failuresOnly, setFailuresOnly] = useState(false);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [probe, setProbe] = useState<Awaited<
    ReturnType<typeof api.testConnection>
  > | null>(null);
  const toast = useToast();
  const action = useAction<unknown>();
  const activity = useSWR<Activity>(
    open ? `/connections/${connection.id}/activity/` : null,
    fetcher,
    { refreshInterval: 30_000 },
  );

  const health = connection.health;
  const failing = health.syncs_failed > 0 || health.deliveries_refused > 0;
  const capabilities = connection.capabilities ?? { installed: true };
  const fixed = capabilities.required_config?.includes("delivery_learner_id");
  const missing = (capabilities.missing_config ?? []).filter(
    (key) => !fixed || key !== "delivery_learner_id",
  );
  const revalidate = [(key: string) => key.startsWith("/connections/")];

  const rules = connection.config.delivery_assignments;
  const needsRecipient =
    fixed &&
    (!Array.isArray(rules) ||
      rules.length !== 1 ||
      capabilities.missing_config?.includes("delivery_learner_id"));
  const needsMapping =
    capabilities.is_source &&
    !connection.config.default_assignment &&
    !Object.keys(connection.assignment_map ?? {}).length;
  async function test() {
    if (testing) return;
    setProbe(null);
    setTesting(true);
    try {
      const result = await api.testConnection(connection.id);
      setProbe(result);
      if (result.ok) toast.success("Connection check passed.");
      else toast.error("Connection check failed", new Error(result.detail));
      await mutate(
        (key) => typeof key === "string" && key.startsWith("/connections/"),
      );
    } catch (error) {
      toast.error("Could not check the connection", error);
    } finally {
      setTesting(false);
    }
  }

  const syncs = activity.data?.syncs.filter(
    (row) => !failuresOnly || !row.succeeded,
  );
  const deliveries = activity.data?.deliveries.filter(
    (row) => !failuresOnly || !["accepted", "duplicate"].includes(row.status),
  );
  const items = [
    { id: "edit", label: "Edit…", run: () => setEditing(true) },
    {
      id: "test",
      label: testing ? "Checking…" : "Test connection",
      disabled: testing || !capabilities.installed,
      hint: capabilities.is_source
        ? "Contact the platform without importing submissions."
        : "Check the configuration without sending a result.",
      run: test,
    },
    {
      id: "sync",
      label: "Sync now",
      hint: "Import pending submissions now.",
      disabled: !capabilities.is_source || !connection.is_active,
      disabledReason: connection.is_active
        ? "Sync is available for submission sources only."
        : "Resume the connection to sync it.",
      run: () =>
        action.run(() => api.syncConnection(connection.id), {
          success: "Sync queued.",
          failure: "Could not start the sync",
          revalidate,
        }),
    },
    {
      id: "pause",
      label: connection.is_active ? "Pause" : "Resume",
      hint: connection.is_active
        ? "Pause polling and delivery while keeping your settings."
        : "Resume polling and delivery.",
      run: () =>
        action.run(
          () =>
            api.updateConnection(connection.id, {
              is_active: !connection.is_active,
            }),
          {
            success: connection.is_active ? "Paused." : "Resumed.",
            failure: "Could not update the connection",
            revalidate,
          },
        ),
    },
    {
      id: "delete",
      label: "Delete…",
      tone: "danger" as const,
      run: () => setDeleting(true),
    },
  ];

  return (
    <Card
      className={clsx(startOpen && "ring-1 ring-accent/40")}
      title={
        <span className="flex flex-wrap items-center gap-2">
          <BrandIcon
            name={connection.connector}
            category="Destination"
            size={32}
          />
          <span
            aria-hidden
            className={clsx(
              "h-1.5 w-1.5 rounded-full",
              !connection.is_active
                ? "bg-ink-faint"
                : failing
                  ? "bg-bad"
                  : "bg-ok",
            )}
          />
          {connection.label}
          <span className="font-mono text-[11.5px] font-normal text-ink-faint">
            {connection.connector}
          </span>
          <span
            className={clsx(
              "text-xs font-medium",
              connection.is_active ? "text-ok" : "text-ink-muted",
            )}
          >
            {connection.is_active ? "Active" : "Paused"}
          </span>
          {failing && (
            <span className="text-xs font-medium text-bad">
              Recent failures
            </span>
          )}
        </span>
      }
      subtitle={
        connection.last_synced_at
          ? `Last sync ${relativeTime(connection.last_synced_at)}`
          : capabilities.is_source
            ? "No syncs yet"
            : "Outbound delivery"
      }
      action={
        <div className="flex flex-wrap items-center gap-2">
          {capabilities.installed && (
            <Link
              className="px-1 py-1.5 text-xs font-medium text-accent hover:underline"
              href={
                "/docs/connectors?connector=" +
                encodeURIComponent(connection.connector)
              }
              aria-label={"Setup guide for " + connection.label}
              prefetch={false}
            >
              Setup guide
            </Link>
          )}
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            className="rounded-md border border-line bg-surface-muted px-2.5 py-1 text-[12px] font-medium text-ink transition-colors hover:border-line-strong"
          >
            <Icon name="history" size={14} className="me-1 inline" />{" "}
            {open ? "Hide activity" : "Activity"}
          </button>
          {canManage && (
            <Menu items={items} label={`Actions for ${connection.label}`} />
          )}
        </div>
      }
    >
      {capabilities.is_source && (
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-[13px] text-ink-muted">
          <Link
            className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline"
            href={
              "/submissions?source=" + encodeURIComponent(connection.connector)
            }
          >
            <Icon name="submissions" size={15} />
            Submissions from {capabilities.title || connection.connector}
          </Link>
          {needsMapping ? (
            <span className="text-warn">
              Choose an assignment before importing.
            </span>
          ) : (
            <>
              <span>
                {connection.config.auto_evaluate === false
                  ? "Save for review"
                  : "Grade on import"}
              </span>
              {!!connection.config.default_assignment && (
                <span>
                  Default · {String(connection.config.default_assignment)}
                </span>
              )}
              {Object.keys(connection.assignment_map ?? {}).length > 0 && (
                <span>
                  Mapped references ·{" "}
                  {Object.keys(connection.assignment_map).length}
                </span>
              )}
            </>
          )}
          {canManage && (
            <Button
              disabled={testing || !capabilities.installed}
              onClick={test}
            >
              <Icon name="eye" size={14} />
              {testing ? "Checking…" : "Check source"}
            </Button>
          )}
        </div>
      )}
      {connection.subscribed_events.length > 0 && (
        <p className="mb-3 text-[13px] text-ink-muted">
          <span className="font-medium text-ink">Subscribed events</span>{" "}
          {connection.subscribed_events.join(" · ")}
          <span className="mt-1 block text-xs">
            {fixed
              ? needsRecipient
                ? "Grade delivery blocked"
                : "One learner · one assignment"
              : Array.isArray(rules) && rules.length
                ? "Selected assignments · " + rules.length
                : "All assignments"}
          </span>
        </p>
      )}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,8rem),1fr))] gap-2">
        {capabilities.is_source && (
          <>
            <Counter label="Imports" value={health.inbound_ok ?? 0} tone="ok" />
            <Counter
              label="Import failures"
              value={health.inbound_failed ?? 0}
              tone="bad"
            />
          </>
        )}
        {capabilities.is_sink && (
          <>
            <Counter label="Sent" value={health.outbound_ok ?? 0} tone="ok" />
            <Counter
              label="Send failures"
              value={health.outbound_failed ?? 0}
              tone="bad"
            />
          </>
        )}
        {capabilities.supports_webhook && (
          <>
            <Counter
              label="Hooks received"
              value={health.deliveries_accepted}
              tone="ok"
            />
            <Counter
              label="Refused"
              value={health.deliveries_refused}
              tone="bad"
            />
          </>
        )}
      </div>
      <p className="mt-2 text-[11.5px] text-ink-faint">
        Counted over the last {health.window_hours} hours.
      </p>

      {connection.last_error && (
        <p className="mt-3 rounded-md border border-bad/30 bg-bad-soft px-2.5 py-1.5 text-[12px] text-bad">
          {connection.last_error}
        </p>
      )}

      {capabilities.installed === false && (
        <p className="mt-3 rounded-md border border-bad/30 bg-bad-soft px-2.5 py-1.5 text-[12px] text-bad">
          This connection needs the <code>{connection.connector}</code>{" "}
          connector. Ask your administrator to install it.
        </p>
      )}

      {needsRecipient && (
        <p className="mt-3 text-[13px] text-warn">
          Choose one learner and one assignment before sending grades.{" "}
          {canManage && (
            <button
              type="button"
              onClick={() => setEditing(true)}
              className="font-medium text-accent hover:underline"
            >
              Set grade recipient
            </button>
          )}
        </p>
      )}
      {missing.length > 0 && (
        <p className="mt-3 rounded-md border border-warn/30 bg-warn-soft px-2.5 py-1.5 text-[12px] text-warn">
          Missing configuration · {missing.join(", ")}
        </p>
      )}

      {probe && (
        <p
          role="status"
          className={clsx(
            "mt-3 rounded-md border px-2.5 py-1.5 text-[12px]",
            probe.ok
              ? "border-ok/30 bg-ok-soft text-ok"
              : "border-bad/30 bg-bad-soft text-bad",
          )}
        >
          {probe.detail}
          {!!probe.unmapped && (
            <span className="mt-2 block text-ink">
              {probe.unmapped_refs?.length
                ? "Unmatched references · " + probe.unmapped_refs.join(", ")
                : "Some work has no matching assignment."}{" "}
              {canManage && (
                <button
                  type="button"
                  onClick={() => setEditing(true)}
                  className="font-medium text-accent hover:underline"
                >
                  Edit mapping
                </button>
              )}
            </span>
          )}
        </p>
      )}

      {connection.webhook_path && (
        <div className="mt-3 flex items-center gap-2">
          <span className="label shrink-0">Inbound URL</span>
          <code className="min-w-0 flex-1 truncate rounded bg-surface-sunken px-2 py-1 font-mono text-[11.5px] text-ink-muted">
            {connection.webhook_path}
          </code>
          <button
            type="button"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(
                  `${window.location.origin}${connection.webhook_path}`,
                );
                toast.success("Copied.");
              } catch (error) {
                toast.error("Could not copy the inbound URL", error);
              }
            }}
            className="shrink-0 rounded-md border border-line px-2 py-1 text-[11.5px] text-ink-muted transition-colors hover:border-line-strong hover:text-ink"
          >
            <Icon name="copy" size={14} className="me-1 inline" /> Copy
          </button>
        </div>
      )}

      {open && activity.error && <ErrorNote error={activity.error} />}
      {open && !activity.error && (
        <div className="mt-4 grid min-w-0 gap-4 border-t border-line pt-4 lg:grid-cols-2">
          <div className="flex flex-wrap items-center justify-between gap-2 lg:col-span-2">
            <label className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={failuresOnly}
                onChange={(event) => setFailuresOnly(event.target.checked)}
                className="h-4 w-4 accent-[rgb(var(--accent))]"
              />
              Show only failures in recent activity
            </label>
            <Button
              disabled={activity.isValidating}
              onClick={() => void activity.mutate()}
            >
              <Icon name="refresh" size={15} /> Refresh
            </Button>
          </div>
          <div
            className={!capabilities.supports_webhook ? "lg:col-span-2" : ""}
          >
            <p className="label pb-1.5">Imports and sent events</p>
            {!activity.data && (
              <p className="text-[12.5px] text-ink-muted">Loading…</p>
            )}
            {syncs?.length === 0 && (
              <p className="text-[12.5px] text-ink-faint">
                {failuresOnly
                  ? "No recent sync failures."
                  : "No syncs recorded."}
              </p>
            )}
            <ul className="space-y-1">
              {(syncs ?? []).map((row) => (
                <li key={row.id} className="well px-2.5 py-1.5 text-[12px]">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={clsx(
                        "delta",
                        row.succeeded
                          ? "bg-ok-soft text-ok"
                          : "bg-bad-soft text-bad",
                      )}
                    >
                      {row.direction === "outbound"
                        ? row.event || "Delivery"
                        : "Import"}{" "}
                      · {row.succeeded ? "OK" : "Failed"}
                    </span>
                    <span className="text-ink-muted">
                      {row.items} item{row.items === 1 ? "" : "s"}
                    </span>
                    <span className="ms-auto text-ink-faint">
                      {relativeTime(row.created_at)}
                    </span>
                  </div>
                  {row.detail && (
                    <p className="mt-1 break-words text-ink-muted">
                      {row.detail}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </div>

          {capabilities.supports_webhook && (
            <div>
              <p className="label pb-1.5">Inbound deliveries</p>
              {!activity.data && (
                <p className="text-[12.5px] text-ink-muted">Loading…</p>
              )}
              {deliveries?.length === 0 && (
                <p className="text-[12.5px] text-ink-faint">
                  {failuresOnly
                    ? "No recent delivery failures."
                    : "No inbound deliveries recorded."}
                </p>
              )}
              <ul className="space-y-1">
                {(deliveries ?? []).map((row) => (
                  <li key={row.id} className="well px-2.5 py-1.5 text-[12px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={clsx(
                          "delta",
                          row.status === "accepted"
                            ? "bg-ok-soft text-ok"
                            : row.status === "duplicate"
                              ? "bg-surface-muted text-ink-muted"
                              : "bg-bad-soft text-bad",
                        )}
                      >
                        {row.status}
                      </span>
                      <span className="font-mono text-ink-muted">
                        {row.event || "—"}
                      </span>
                      <span className="ms-auto text-ink-faint">
                        {relativeTime(row.created_at)}
                      </span>
                    </div>
                    {row.reason && (
                      <p className="mt-1 break-words text-ink-muted">
                        {row.reason_code && (
                          <span className="font-mono me-1.5 text-ink-faint">
                            {row.reason_code}
                          </span>
                        )}
                        {row.reason}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {editing && (
        <ConnectionEditor
          open
          onClose={() => setEditing(false)}
          onSaved={() => setProbe(null)}
          connection={connection}
        />
      )}

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        tone="danger"
        confirmLabel="Delete connection"
        busy={action.busy}
        title={`Delete ${connection.label}?`}
        description={`Deleting this connection removes its saved ${connection.connector} credentials.`}
        consequence={
          connection.webhook_path
            ? "The inbound URL stops accepting pushes immediately. Update any services that send work to it."
            : "GradeLLM will stop using this connection for imports and delivery."
        }
        onConfirm={async () => {
          const done = await action.run(
            () => api.deleteConnection(connection.id),
            {
              success: "Connection deleted.",
              failure: "Could not delete the connection",
              revalidate,
            },
          );
          if (done !== null) setDeleting(false);
        }}
      />
    </Card>
  );
}

function Counter({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone: "ok" | "bad";
}) {
  return (
    <div className="well px-3 py-2">
      <p className="label">{label}</p>
      <p
        className={clsx(
          "figure mt-1 text-[20px]",
          value === 0
            ? "text-ink-faint"
            : tone === "ok"
              ? "text-ink"
              : "text-bad",
        )}
      >
        {value}
      </p>
    </div>
  );
}

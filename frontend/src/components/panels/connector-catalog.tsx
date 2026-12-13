"use client";
import { BrandIcon } from "@/components/brand-icon";
import Link from "next/link";
import { useEffect, useState } from "react";

import { FilterChip } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { Empty } from "@/components/primitives";
import type { Capabilities, ConnectorDescription } from "@/lib/api";

const highlights: Record<string, [string, string]> = {
  lark: ["Messaging", "Send a grading update to a Lark group bot."],
  todoist: [
    "Tasks",
    "Create a project task and prioritize runs that need review.",
  ],
  loki: [
    "Monitoring",
    "Stream grading events to Grafana Loki with service and event labels.",
  ],
  windmill: [
    "Automation",
    "Start a Windmill script or flow from a grading event.",
  ],
  pushover: [
    "Alerts",
    "Send a device notification with a short grade summary.",
  ],
  axiom: ["Monitoring", "Write each grading event to an Axiom dataset."],
  dingtalk: ["Messaging", "Notify a DingTalk group through a custom robot."],
  wecom: ["Messaging", "Post a short result to a WeCom group robot."],
  zoho_cliq: [
    "Messaging",
    "Share a summary through a Zoho Cliq incoming webhook.",
  ],
  pushbullet: ["Alerts", "Deliver a note to linked devices."],
  splunk_hec: [
    "Monitoring",
    "Send structured JSON to a Splunk HTTP Event Collector.",
  ],
  new_relic_logs: ["Monitoring", "Record grading events in New Relic Logs."],
  activepieces: [
    "Automation",
    "Start an Activepieces flow using a webhook trigger.",
  ],
  node_red: ["Automation", "Feed event JSON into a Node-RED HTTP endpoint."],
  pabbly: ["Automation", "Deliver a grading event to Pabbly Connect."],
  tines: ["Automation", "Start a Tines story using a webhook action."],
};
const pushDestinations = new Set([
  "ntfy",
  "gotify",
  "pushbullet",
  "pushover",
  "sns",
  "telegram",
  "telegram_bot",
  "slack",
  "slack_blocks",
  "slack_webhook",
  "discord",
  "teams",
  "lark",
  "dingtalk",
  "wecom",
  "zoho_cliq",
  "twilio",
  "sendgrid",
  "resend",
  "postmark",
  "mailgun",
]);
const categories: Record<string, (item: ConnectorDescription) => boolean> = {
  All: () => true,
  "Recently added": (item) => Object.hasOwn(highlights, item.name),
  "Import submissions": (item) => item.is_source,
  "Send results": (item) => item.is_sink,
  "Push notifications": (item) =>
    item.is_sink && pushDestinations.has(item.name),
  "Receive webhooks": (item) => item.supports_webhook,
};
type Platform = Capabilities["connectors"][number];

export function connectorSummary(item: Platform) {
  return [
    item.is_source && "Import submissions",
    item.is_sink && "Send results",
    item.supports_webhook && "Receive webhooks",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function matchesPlatform(
  item: Platform,
  query: string,
  events: string[] = [],
) {
  const terms = query.trim().toLowerCase().split(/\s+/);
  const text = [
    item.name,
    item.title,
    connectorSummary(item),
    pushDestinations.has(item.name) ? "push notifications alerts" : "",
    ...events,
    ...(highlights[item.name] ?? []),
  ]
    .join(" ")
    .toLowerCase();
  return terms.every((term) => text.includes(term));
}

const featured = [
  "github",
  "google_classroom",
  "moodle",
  "gitlab",
  "telegram",
  "ntfy",
  "gotify",
  "webhook",
  "cloudevents",
  "discord",
  "canvas",
  "google_sheets",
  "figma",
  "todoist",
  "notion",
  "loki",
  ...Object.keys(highlights),
];

export function featuredFirst(a: Platform, b: Platform) {
  const rank = (name: string) =>
    featured.includes(name) ? featured.indexOf(name) : featured.length;
  return rank(a.name) - rank(b.name) || a.title.localeCompare(b.title);
}

const chunk = 18;
export function ConnectorCatalog({
  items,
  task,
  requested = null,
  onClearRequest,
  onChoose,
}: {
  items: ConnectorDescription[];
  task?: string | null;
  requested?: string | null;
  onClearRequest?: () => void;
  onChoose?: (name: string) => void;
}) {
  const [category, setCategory] = useState(
    task === "import"
      ? "Import submissions"
      : task === "results"
        ? "Send results"
        : task === "push"
          ? "Push notifications"
          : "All",
  );
  const [direct, setDirect] = useState(requested);
  const [typed, setTyped] = useState("");
  const query = direct ?? typed;
  const [limit, setLimit] = useState(chunk);
  const [event, setEvent] = useState("");
  const [sort, setSort] = useState("featured");
  useEffect(() => {
    setDirect(requested);
    if (requested) {
      setCategory("All");
      setTyped("");
      setEvent("");
      setLimit(chunk);
    }
  }, [requested]);
  function search(value: string) {
    setTyped(value);
    setLimit(chunk);
    if (direct) {
      setDirect(null);
      onClearRequest?.();
    }
  }
  const events = Array.from(
    new Set(items.flatMap((item) => item.events)),
  ).sort();
  const matches = items
    .filter((item) => {
      if (
        !categories[category](item) ||
        (event && !item.events.includes(event))
      )
        return false;
      return direct
        ? item.name === direct
        : matchesPlatform(item, query, item.events);
    })
    .sort(
      sort === "featured"
        ? featuredFirst
        : (a, b) => a.title.localeCompare(b.title),
    );
  function reset() {
    setCategory("All");
    search("");
    setEvent("");
  }
  return (
    <div className="space-y-4">
      <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,14rem)_minmax(0,11rem)]">
        <div className="relative min-w-0 sm:col-span-2 lg:col-span-1">
          <Icon
            name="search"
            size={16}
            className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
          />
          <TextInput
            type="search"
            aria-label="Search connectors"
            placeholder="Find a platform or event"
            value={query}
            className="ps-9"
            onChange={(e) => search(e.target.value)}
          />
        </div>
        <div className="min-w-0 max-w-full">
          <SelectInput
            aria-label="Supported event"
            value={event}
            onChange={(e) => {
              setEvent(e.target.value);
              setLimit(chunk);
            }}
          >
            <option value="">All events</option>
            {events.map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </SelectInput>
        </div>
        <div className="min-w-0">
          <SelectInput
            aria-label="Sort connectors"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setLimit(chunk);
            }}
          >
            <option value="featured">Featured first</option>
            <option value="name">Name A–Z</option>
          </SelectInput>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {Object.keys(categories).map((key) => (
          <FilterChip
            key={key}
            active={category === key}
            onClick={() => {
              setCategory(key);
              setLimit(chunk);
            }}
          >
            {key}
          </FilterChip>
        ))}
        {(event || category !== "All" || query) && (
          <button
            type="button"
            className="py-2 text-xs font-medium text-accent hover:underline"
            onClick={reset}
          >
            Clear filters
          </button>
        )}
        <span
          className="ms-auto text-xs tabular-nums text-ink-muted"
          role="status"
        >
          {matches.length} {matches.length === 1 ? "connector" : "connectors"}
        </span>
      </div>
      {!matches.length ? (
        <Empty>
          {direct && !items.some((item) => item.name === direct)
            ? "This connector isn’t installed here. Clear filters to browse available platforms."
            : "No connectors match. Try a different filter or search."}
        </Empty>
      ) : (
        <div
          className={
            "panel grid min-w-0 items-start gap-x-8 px-4 sm:px-5" +
            (matches.length > 1 ? " xl:grid-cols-2" : "")
          }
        >
          {matches.slice(0, limit).map((item) => {
            const [kind, description] = highlights[item.name] ?? [
              item.is_source ? "Source" : "Destination",
              connectorSummary(item),
            ];
            const keys = [
              ...new Set([...item.required_config, ...item.secret_config]),
            ];
            return (
              <article
                key={item.name}
                className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3 gap-y-1.5 border-line py-4 [overflow-wrap:anywhere] [&:nth-child(n+2)]:border-t xl:[&:nth-child(2)]:border-t-0"
              >
                <BrandIcon name={item.name} category={kind} size={36} />
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold">{item.title}</h2>
                  <p className="mt-0.5 text-[13px] leading-5 text-ink-muted">
                    {description}
                  </p>
                  {event && (
                    <code className="text-xs text-accent">{event}</code>
                  )}
                </div>
                <div className="col-span-2 flex flex-wrap items-center justify-between gap-2 sm:col-span-1 sm:col-start-2">
                  <details
                    key={direct ?? "browse"}
                    open={Boolean(direct)}
                    className="min-w-0 text-xs text-ink-muted open:w-full"
                  >
                    <summary className="cursor-pointer hover:text-ink">
                      Setup details
                    </summary>
                    <dl className="mt-3 space-y-2 rounded-md bg-surface-muted p-3">
                      <div>
                        <dt className="font-medium text-ink">Fields</dt>
                        <dd>
                          {keys
                            .map(
                              (key) =>
                                key.replaceAll("_", " ") +
                                (item.secret_config.includes(key)
                                  ? " (secret)"
                                  : ""),
                            )
                            .join(", ") || "None"}
                        </dd>
                      </div>
                      <div>
                        <dt className="font-medium text-ink">Events</dt>
                        <dd>{item.events.join(", ") || "No subscriptions"}</dd>
                      </div>
                    </dl>
                  </details>
                  <Link
                    href={
                      "/docs/connectors?connector=" +
                      encodeURIComponent(item.name)
                    }
                    aria-label={"Setup guide for " + item.title}
                    className="ms-auto py-1.5 text-xs font-medium text-accent hover:underline"
                    prefetch={false}
                  >
                    Setup guide
                  </Link>
                  {onChoose && (
                    <Button
                      aria-label={"Connect " + item.title}
                      onClick={() => onChoose(item.name)}
                    >
                      Connect
                    </Button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
      {matches.length > limit && (
        <div className="flex justify-center">
          <Button onClick={() => setLimit(limit + chunk)}>
            Show more · {matches.length - limit} remaining
          </Button>
        </div>
      )}
    </div>
  );
}

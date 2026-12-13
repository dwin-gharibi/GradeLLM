"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Check, Search } from "lucide-react";
import useSWR from "swr";

import { BrandIcon } from "@/components/brand-icon";
import type { Capabilities } from "@/lib/api";
import { SITE_ONLY } from "@/lib/site-mode";
import Link from "./guide-link";
import styles from "./connector-guide.module.css";

type Platform = Capabilities["connectors"][number] & {
  events?: string[];
  required_config?: string[];
  secret_config?: string[];
  required_credentials?: string[];
};

const endpoint =
  (process.env.NEXT_PUBLIC_API_BASE ?? "/api/v1") + "/capabilities/";

async function readCatalog(url: string): Promise<Platform[]> {
  const response = await fetch(url, {
    credentials: "omit",
    referrerPolicy: "no-referrer",
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(12000),
  });
  if (!response.ok) throw Error("Catalog unavailable");
  const result = await response.json();
  if (!Array.isArray(result?.connectors)) throw Error("Catalog unavailable");
  return (result.connectors as Platform[])
    .slice()
    .sort((a, b) => a.title.localeCompare(b.title));
}

const repositories = new Set(["github", "gitlab", "bitbucket"]);
const gradebooks = new Set([
  "blackboard",
  "brightspace",
  "canvas",
  "google_classroom",
  "juniora",
  "moodle",
  "schoology",
]);
function fixedTarget(item: Platform) {
  return item.required_config?.includes("delivery_learner_id");
}
const examples = new Map([
  [
    "canvas",
    "Choose a course and the external assignment ID. Submit one practice attempt in Canvas and check that the correct learner appears after import.",
  ],
  [
    "moodle",
    "Use the Moodle assignment ID, separate from the local assignment. Test with a file attachment. Entries without downloadable files are skipped.",
  ],
  [
    "blackboard",
    "Choose a test course and a gradebook column. Verify a practice attempt in that column before enabling grade delivery.",
  ],
  [
    "google_classroom",
    "Identify the course and coursework separately. Use one submitted practice exercise to check the attachment and learner before enabling delivery.",
  ],
  [
    "google_drive",
    "Use a dedicated folder containing one downloadable file. Check the owner and filename on import. Files the adapter cannot download are skipped.",
  ],
  [
    "figma",
    "Choose a file key for a practice design. Check for the design JSON after import. A sync skips a version it has already seen.",
  ],
  [
    "quera",
    "Start with a practice problem. Check the imported solution and its assignment before grading. This adapter imports work only.",
  ],
  [
    "quera_judge",
    "Use a practice judge submission. Verify that its language and source file are correct. Subsequent polls use a cursor to skip earlier submissions.",
  ],
  [
    "juniora_classroom",
    "Submit one practice class exercise. Inspect the imported source or attachment before grading. This adapter does not send grades back.",
  ],
  [
    "telegram",
    "Use a private test chat. Choose polling or an inbound webhook for the bot. Set Notification chat ID if a notification has no recipient.",
  ],
  [
    "telegram_bot",
    "Use a private bot chat. A live sync can process commands and send replies. Test the bot identity before allowing real messages.",
  ],
  [
    "lti_ags",
    "Ask the LMS administrator for the registration and one gradebook line item. Match a test learner to its LTI user ID and release one practice grade.",
  ],
  [
    "webhook",
    "Use a private HTTPS receiver. Configure a signing secret on both sides and verify the signature against the original request bytes.",
  ],
  [
    "cloudevents",
    "Prepare an endpoint that accepts structured CloudEvents JSON. Check the event type and data received for one practice run.",
  ],
  [
    "loki",
    "Use the Loki push endpoint ending in /loki/api/v1/push. Search the test stream for the selected event after delivery.",
  ],
  [
    "splunk_hec",
    "Use the full collector endpoint ending in /services/collector/event. Check the intended index after one practice event.",
  ],
  [
    "new_relic_logs",
    "Use your region’s log API endpoint ending in /log/v1. Verify that a practice event reaches the intended account.",
  ],
  [
    "windmill",
    "Use the asynchronous run URL for a test script or flow. Check its run history and inputs before enabling production automation.",
  ],
  [
    "ntfy",
    "Set the server root and a private test topic separately. Verify the message from a device subscribed to that topic.",
  ],
  [
    "gotify",
    "Set the server root. The adapter appends /message. Check the receiving application after a practice event.",
  ],
]);

function example(item: Platform) {
  const note = examples.get(item.name);
  if (note) return note;
  if (repositories.has(item.name)) {
    return "Use a private practice repository. Polling checks the branch head, defaulting to main. Push a new commit and compare its revision with the imported work.";
  }
  if (gradebooks.has(item.name)) {
    return "Choose a test course and activity. Import a practice attempt through this connection and compare the learner and activity with the original record.";
  }
  if (fixedTarget(item)) {
    return "Use one connection for one learner and one assignment. Confirm that the remote account, enrollment, submission or callback belongs to that learner before activating delivery.";
  }
  if (item.is_source) {
    return "Prepare a practice submission you can recognize by filename and learner. Verify its assignment before turning on automatic grading.";
  }
  if (item.secret_config?.includes("webhook_url")) {
    return (
      "Create an incoming webhook in a private test destination on " +
      item.title +
      ". Enter the generated URL in Credentials. GradeLLM sends the selected events to that URL."
    );
  }
  return (
    "Use a test account or isolated destination on " +
    item.title +
    ". Confirm the named resource belongs to the right account and that the connection can write to it."
  );
}

function directions(item: Platform) {
  return (
    [
      item.is_source && "Import submissions",
      item.supports_webhook && "Receive webhooks",
      item.is_sink && "Send events",
    ]
      .filter(Boolean)
      .join(" · ") || "No data transfer listed"
  );
}

function Names({ fields }: { fields: string[] }) {
  return fields.length ? (
    <>
      {fields.map((field, index) => (
        <span key={field}>
          {index > 0 && ", "}
          <code>{field}</code>
        </span>
      ))}
    </>
  ) : (
    <>None listed</>
  );
}

function Requirements({ item }: { item: Platform }) {
  const config = new Set(item.required_config ?? []);
  if (fixedTarget(item)) config.add("delivery_assignments");
  const secrets = new Set([
    ...(item.secret_config ?? []),
    ...(item.required_credentials ?? []),
  ]);
  const required = new Set([...config, ...(item.required_credentials ?? [])]);
  const documented = item.secret_config !== undefined;
  return (
    <>
      <p>{example(item)}</p>
      <dl className={styles.fields}>
        <div>
          <dt>Required settings</dt>
          <dd>
            {documented ? (
              <Names fields={[...config].filter((key) => !secrets.has(key))} />
            ) : (
              "Check Setup details in the signed-in catalog."
            )}
          </dd>
        </div>
        <div>
          <dt>Required credentials</dt>
          <dd>
            {documented ? (
              <Names fields={[...secrets].filter((key) => required.has(key))} />
            ) : (
              "See the connection editor."
            )}
          </dd>
        </div>
        {documented && [...secrets].some((key) => !required.has(key)) && (
          <div>
            <dt>Other credential fields</dt>
            <dd>
              <Names
                fields={[...secrets].filter((key) => !required.has(key))}
              />
            </dd>
          </div>
        )}
        <div>
          <dt>Incoming submissions</dt>
          <dd>
            {item.is_source
              ? item.supports_webhook
                ? "Polling or inbound webhook"
                : "Polling and manual sync"
              : "No submission import"}
          </dd>
        </div>
        <div>
          <dt>Delivery events</dt>
          <dd>
            {item.is_sink ? (
              <Names fields={item.events ?? []} />
            ) : (
              "No outbound delivery"
            )}
          </dd>
        </div>
      </dl>
      {(item.name === "google_drive" || item.name === "google_classroom") && (
        <p>
          For Google, supply an access token for temporary access or a refresh
          token, client ID and client secret together for renewal.
        </p>
      )}
      {item.name === "lti_ags" && (
        <p>
          Use the RSA private key corresponding to the LMS registration. A
          release requires exactly one local assignment and a learner map.
        </p>
      )}
      {fixedTarget(item) && (
        <p>
          In the API, set <code>config.delivery_learner_id</code> to the local
          learner UUID and <code>config.delivery_assignments</code> to an array
          containing one local assignment UUID. Keep the external destination in
          its own field. For example, a Sakai student ID can differ from the
          GradeLLM learner UUID.
        </p>
      )}
      {item.name === "webhook" && (
        <p>
          Follow the <Link href="/docs/webhooks">signed delivery tutorial</Link>{" "}
          to test the receiving application.
        </p>
      )}
      <p>
        These are field names only. Provider permissions and authentication
        choices can require additional fields. Enter sensitive values only in
        the connection editor’s credential fields.
      </p>
    </>
  );
}

function Setup({ item }: { item: Platform }) {
  const event = item.events?.includes("grade.released")
    ? "grade.released"
    : item.events?.[0];
  return (
    <ol>
      <li>
        Open the{" "}
        <Link
          href={
            "/integrations?view=catalog&connector=" +
            encodeURIComponent(item.name)
          }
        >
          connection catalog for {item.title}
        </Link>
        . Choose <strong>Connect</strong> on the matching entry. Give the
        connection a specific label such as <em>Practice course, section A</em>.
      </li>
      <li>
        Enter the platform settings and credentials. Clear{" "}
        <strong>Active</strong> while preparing the connection. Use a
        destination with no real learner data.
      </li>
      {item.is_source && (
        <li>
          Choose a <strong>Default assignment</strong> or use{" "}
          <strong>Map a platform reference</strong> for each external activity.
          A mapping takes precedence over the default. Clear{" "}
          <strong>Grade on import</strong> to inspect the first import manually.
        </li>
      )}
      {item.is_sink && (
        <li>
          Under <strong>Send these events</strong>, select only what the
          recipient needs.
          {event && (
            <>
              {" "}
              For a first test, select <code>{event}</code>.
            </>
          )}
          {item.name === "lti_ags" ? (
            <>
              {" "}
              Choose the <strong>Gradebook assignment</strong> and map the
              practice learner to the correct LTI user ID.
            </>
          ) : fixedTarget(item) ? (
            <>
              {" "}
              Under <strong>Grade recipient</strong>, choose the{" "}
              <strong>Gradebook assignment</strong>. Use{" "}
              <strong>Find a learner</strong> to search by name or email, or
              paste the GradeLLM UUID into <strong>Workspace learner ID</strong>
              . Compare the selected learner with the remote record.
            </>
          ) : (
            <>
              {" "}
              Under <strong>Send results for</strong>, restrict delivery to the
              practice assignment.
            </>
          )}
        </li>
      )}
      <li>
        Select <strong>Add</strong>. Find the saved label under{" "}
        <Link href="/integrations">Connections</Link>.
      </li>
      {item.supports_webhook && (
        <li>
          For push delivery, copy the saved <strong>Inbound URL</strong> into
          the provider’s webhook settings. Verify sender authentication before
          activation. Have an administrator configure <code>use_webhook</code>{" "}
          to skip scheduled polling. Use polling if an authenticated webhook
          cannot be configured.
        </li>
      )}
    </ol>
  );
}

function Verify({ item }: { item: Platform }) {
  return (
    <>
      <ol>
        <li>
          {item.is_source ? (
            <>
              Select <strong>Check source</strong>.{" "}
              {item.name === "telegram_bot"
                ? "This verifies bot credentials without reading or sending messages."
                : "Review the mapped, unchanged and unmapped counts. The check imports nothing. Fix unexpected references with Edit mapping."}
            </>
          ) : (
            <>
              Choose <strong>Test connection</strong> from the actions menu.
              This checks configuration completeness. A passing result cannot
              confirm access or delivery to {item.title}.
            </>
          )}
        </li>
        <li>
          Choose <strong>Resume</strong> in the actions menu once the settings
          are correct.
        </li>
        {item.is_source && (
          <li>
            {item.supports_webhook ? (
              "Send one practice item through the webhook, or choose Sync now if you use polling."
            ) : (
              <>
                Choose <strong>Sync now</strong> to queue a poll.
              </>
            )}{" "}
            Open <strong>Activity</strong> and check the import. Confirm the
            file, learner and assignment under{" "}
            <Link href={"/submissions?source=" + encodeURIComponent(item.name)}>
              Submissions from {item.title}
            </Link>
            .
          </li>
        )}
        {item.is_sink && (
          <li>
            {repositories.has(item.name)
              ? "Grade the imported commit. Check the status for that revision in the repository."
              : item.events?.includes("grade.released")
                ? "If you selected grade.released, grade and release a synthetic attempt. Check the exact recipient and score or event in the destination."
                : "Trigger one subscribed event using practice data. Check the correct destination for the resulting message or record."}{" "}
            Compare its time with the outbound entry in{" "}
            <strong>Activity</strong>.
          </li>
        )}
      </ol>
      {gradebooks.has(item.name) && (
        <aside>
          Grade return requires a submission imported through this same
          connection. A manually uploaded file with the same learner name cannot
          supply the original platform identifiers.
        </aside>
      )}
      {fixedTarget(item) && (
        <aside>
          If you see <strong>Grade delivery blocked</strong>, choose{" "}
          <strong>Set grade recipient</strong> and save both mappings. Releases
          for other learners or assignments are skipped. Activating the
          connection does not replay earlier grades.
        </aside>
      )}
      {repositories.has(item.name) && (
        <aside>
          Repository status updates require the original imported revision and
          connection. A completed run can still be private. Status events and
          grade releases are separate.
        </aside>
      )}
    </>
  );
}

function PublicConnectorGuide() {
  const [query, setQuery] = useState("");
  const term = query.trim().toLowerCase().replaceAll(" ", "_");
  const matches = Array.from(examples).filter(([name]) => name.includes(term));
  return (
    <>
      <h2 id="choose-connector">Find your platform</h2>
      <p>
        In your GradeLLM workspace, open <strong>Integrations</strong> and
        search the catalog for a platform. Check whether it imports submissions,
        sends results or receives webhooks. Your deployment determines which
        connectors and fields are available.
      </p>
      <h2 id="prerequisites">Prepare access and settings</h2>
      <p>
        You need <code>analytics.read</code> to view connections and{" "}
        <code>integration.manage</code> to add or test them. Choose a practice
        assignment and a private destination. Gather the account, course or
        channel identifiers listed in the catalog.
      </p>
      <h2 id="connect">Add the connection</h2>
      <ol>
        <li>
          Select <strong>Connect</strong> and give the connection a name. Leave{" "}
          <strong>Active</strong> off while you configure it.
        </li>
        <li>
          Enter secrets in <strong>Credentials</strong>. For imports, map the
          external activity to your practice assignment. For deliveries, choose
          the event and confirm the recipient.
        </li>
        <li>
          Save and test the connection. Activate it for a practice transfer only
          after checking the account and destination.
        </li>
      </ol>
      <h2 id="verify">Verify a practice transfer</h2>
      <p>
        Find a practice exercise by connector ID. For other platforms, follow
        the <Link href="/docs/integrations">integration workflow</Link>.
      </p>
      <div className={styles.picker}>
        <div className={styles.filters}>
          <label>
            <Search size={16} aria-hidden />
            <input
              type="search"
              aria-label="Search connector examples"
              placeholder="Connector ID"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>
        {matches.length ? (
          <dl className={styles.fields}>
            {matches.map(([name, note]) => (
              <div key={name}>
                <dt className="flex items-center gap-2">
                  <BrandIcon name={name} size={24} />
                  <code>{name}</code>
                </dt>
                <dd>{note}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p role="status">
            No matching exercise. Clear the search to see all examples.
          </p>
        )}
      </div>
      <h2 id="troubleshoot">Resolve missing activity</h2>
      <p>
        Inspect the last sync or delivery in <strong>Activity</strong>. Check
        the assignment mapping for missing imports. For a missing grade, confirm
        the instructor released it and the connection subscribes to{" "}
        <code>grade.released</code>. Pause delivery before correcting a
        destination.
      </p>
    </>
  );
}

export default function ConnectorGuide() {
  return SITE_ONLY ? <PublicConnectorGuide /> : <WorkspaceConnectorGuide />;
}

function WorkspaceConnectorGuide() {
  const { data, error, mutate } = useSWR<Platform[]>(endpoint, readCatalog, {
    shouldRetryOnError: false,
  });
  const [selection, setSelection] = useState("");
  const [search, setSearch] = useState("");
  const [direction, setDirection] = useState("all");
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function sync() {
      setSelection(
        new URLSearchParams(window.location.search).get("connector") ?? "",
      );
    }
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  const first = data?.find((item) => item.name === "github") ?? data?.[0];
  const current = selection
    ? data?.find((item) => item.name === selection)
    : first;
  const matches = (data ?? []).filter((item) => {
    if (direction === "source" && !item.is_source) return false;
    if (direction === "sink" && !item.is_sink) return false;
    if (direction === "webhook" && !item.supports_webhook) return false;
    const text = [
      item.name,
      item.title,
      directions(item),
      ...(item.events ?? []),
      ...(item.required_config ?? []),
    ]
      .join(" ")
      .toLowerCase();
    return search
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .every((word) => text.includes(word));
  });
  const activeIndex = Math.max(
    0,
    matches.findIndex((item) => item.name === current?.name),
  );
  useEffect(() => {
    const viewport = list.current;
    const entry = viewport?.querySelector<HTMLElement>('[tabindex="0"]');
    if (!viewport || !entry) return;
    const box = entry.getBoundingClientRect();
    const container = viewport.getBoundingClientRect();
    if (box.top < container.top || box.bottom > container.bottom) {
      viewport.scrollTop += box.top - container.top - 4;
    }
  }, [activeIndex, search, direction, data]);

  function choose(item: Platform) {
    setSelection(item.name);
    const url = new URL(window.location.href);
    url.searchParams.set("connector", item.name);
    url.hash = "";
    window.history.replaceState(window.history.state, "", url);
  }

  return (
    <>
      <h2 id="choose-connector">Find your platform</h2>
      <p>
        Choose a connector to see its setup fields, event subscriptions and a
        practice exercise. This list comes from the current deployment. You can
        share the selected guide by copying its address.
      </p>
      {error && !data ? (
        <aside role="alert">
          The connector catalog is unavailable.{" "}
          <button
            type="button"
            className="text-accent underline"
            onClick={() => void mutate()}
          >
            Retry
          </button>
        </aside>
      ) : !data ? (
        <p role="status">Loading available connectors…</p>
      ) : !data.length ? (
        <p>No connectors are installed on this deployment.</p>
      ) : (
        <div className={styles.picker}>
          <div className={styles.filters}>
            <label>
              <Search size={16} aria-hidden />
              <input
                type="search"
                aria-label="Search connectors"
                placeholder="Platform, field or event"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && matches.length === 1)
                    choose(matches[0]);
                }}
              />
            </label>
            <select
              aria-label="Filter by connector capability"
              value={direction}
              onChange={(event) => setDirection(event.target.value)}
            >
              <option value="all">All capabilities</option>
              <option value="source">Import submissions</option>
              <option value="sink">Send events</option>
              <option value="webhook">Receive webhooks</option>
            </select>
          </div>
          <div className={styles.count} role="status">
            {matches.length} of {data.length} connectors
            {(search || direction !== "all") && (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setDirection("all");
                }}
              >
                Clear filters
              </button>
            )}
          </div>
          <span className="sr-only" id="connector-keys">
            Use the arrow keys to browse platforms. Press Enter to choose a
            connector.
          </span>
          <div
            className={styles.list}
            role="group"
            ref={list}
            aria-label="Available connectors"
            aria-describedby="connector-keys"
          >
            {matches.map((item, index) => (
              <button
                type="button"
                key={item.name}
                aria-pressed={current?.name === item.name}
                tabIndex={index === activeIndex ? 0 : -1}
                onKeyDown={(event) => {
                  const entries = list.current?.querySelectorAll("button");
                  if (!entries) return;
                  const rtl =
                    getComputedStyle(event.currentTarget).direction === "rtl";
                  const columns =
                    entries.length > 1 &&
                    entries[0].offsetTop === entries[1].offsetTop
                      ? 2
                      : 1;
                  const destination = new Map([
                    ["Home", 0],
                    ["End", entries.length - 1],
                    ["ArrowUp", index - columns],
                    ["ArrowDown", index + columns],
                    ["ArrowLeft", index + (rtl ? 1 : -1)],
                    ["ArrowRight", index + (rtl ? -1 : 1)],
                  ]).get(event.key);
                  if (destination === undefined) return;
                  event.preventDefault();
                  entries[destination]?.focus();
                }}
                aria-label={item.title}
                onClick={() => choose(item)}
              >
                <BrandIcon
                  name={item.name}
                  size={30}
                  category={item.is_source ? "Source" : "Destination"}
                />
                <span className="min-w-0">
                  <strong>{item.title}</strong>
                  <small>{directions(item)}</small>
                </span>
                {current?.name === item.name && <Check aria-hidden size={16} />}
              </button>
            ))}
          </div>
          {!matches.length && (
            <p>Try the platform name alone or clear the capability filter.</p>
          )}
          {selection && !current && (
            <p role="alert">
              This connector is unavailable here. Choose an installed platform
              above.
            </p>
          )}
          {current && (
            <div className={styles.current} aria-live="polite">
              <BrandIcon
                name={current.name}
                size={36}
                category={current.is_source ? "Source" : "Destination"}
              />
              <span>
                <strong>{current.title}</strong>
                <code>{current.name}</code>
              </span>
              <Link href="#prerequisites">
                Read setup <ArrowUpRight size={14} aria-hidden />
              </Link>
            </div>
          )}
        </div>
      )}
      <h2 id="prerequisites">Prepare access and settings</h2>
      <p>
        Viewing workspace connections requires <code>analytics.read</code>.
        Adding, testing and changing connections requires{" "}
        <code>integration.manage</code>.
      </p>
      {current && <Requirements item={current} />}
      <h2 id="connect">Add the connection</h2>
      {current ? (
        <Setup item={current} />
      ) : (
        <p>
          Choose an installed connector above to see its configuration steps.
        </p>
      )}
      <h2 id="verify">Verify a practice transfer</h2>
      {current ? (
        <Verify item={current} />
      ) : (
        <p>
          Use a practice assignment and synthetic data to test each direction
          separately.
        </p>
      )}
      <h2 id="troubleshoot">Resolve missing activity</h2>
      <ul>
        {current?.is_source && (
          <li>
            <strong>No new submissions.</strong> Review the assignment mapping
            and check for unchanged attempts. Scheduled imports require a
            running scheduler and worker.
          </li>
        )}
        {current?.supports_webhook && (
          <li>
            <strong>Webhook refused.</strong> Check the URL, activation and
            signature settings. Inspect the latest inbound delivery in Activity
            before sending a new test event.
          </li>
        )}
        {current?.is_sink && (
          <li>
            <strong>No outbound event.</strong> Check the subscription,
            assignment scope and workspace notification settings. A private
            grade has no release event until an instructor publishes it.
          </li>
        )}
        <li>
          <strong>Unexpected destination.</strong> Pause the connection before
          troubleshooting. Check access on the receiving platform and review the{" "}
          <Link href="/docs/integrations">integration workflow</Link> before
          resuming.
        </li>
      </ul>
    </>
  );
}

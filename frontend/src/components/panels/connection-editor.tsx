"use client";

import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";

import { ErrorNote } from "@/components/primitives";
import { Icon } from "@/components/icon";
import { Dialog } from "@/components/ui/dialog";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
  Toggle,
  fieldErrors,
} from "@/components/panels/form";
import {
  api,
  fetcher,
  type Assignment,
  type Connection,
  type ConnectorDescription,
  type Me,
} from "@/lib/api";
import type { LearnerRow } from "@/lib/panels";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";

const eventLabels: Record<string, string> = {
  "submission.received": "New submission",
  "run.completed": "Grading finished",
  "run.needs_review": "Review requested",
  "grade.released": "Published grade and score",
};

type Match = [learner: string, user: string];

const s3Fields = [
  { key: "bucket", label: "Source bucket", placeholder: "practice-inbox" },
  {
    key: "prefix",
    label: "Folder prefix",
    placeholder: "week1/",
    hint: "Optional. End a folder name with /. Leave blank to read the entire bucket.",
  },
  {
    key: "region",
    label: "Region",
    placeholder: "us-east-1",
    hint: "Use the bucket’s actual region. Defaults to us-east-1.",
  },
  {
    key: "endpoint_url",
    label: "S3 API endpoint",
    placeholder: "https://inbox.example.edu:9000",
    hint: "Leave blank for Amazon S3. For MinIO or a compatible service, ask an operator to approve the exact API hostname first. Use the HTTPS origin only.",
  },
];

function s3Errors(config: Record<string, unknown>) {
  const errors: Record<string, string[]> = {};
  const bucket = String(config.bucket ?? "").trim();
  const region = String(config.region ?? "").trim();
  const endpoint = String(config.endpoint_url ?? "").trim();
  if (
    bucket &&
    (!/^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/.test(bucket) ||
      bucket.includes(".."))
  )
    errors.bucket = [
      "Enter just the bucket name, using 3–63 lowercase letters, numbers, dots or hyphens.",
    ];
  if (region && !/^[a-z0-9][a-z0-9-]{0,62}$/.test(region))
    errors.region = ["Use a region code such as eu-west-1."];
  if (endpoint) {
    try {
      const url = new URL(endpoint);
      if (!/^https?:\/\/[^/?#@\\\s]+\/?$/i.test(endpoint) || !url.hostname)
        throw new Error();
    } catch {
      errors.endpoint_url = [
        "Use the API origin only. Remove any path, query, fragment or credentials.",
      ];
    }
  }
  return errors;
}

const workspaceId = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
const recipientLabels: Record<string, string> = {
  user_id: "External user ID",
  student_id: "External student ID",
  enrollment_id: "External enrollment ID",
  submission_id: "External submission ID",
  identity_key: "External identity key",
  callback_url: "Learner callback URL",
};

function rosterProblem(rows: Match[], required: boolean) {
  if (required && !rows.length)
    return "Match at least one learner before sending grades.";
  const learners = new Set<string>();
  const users = new Set<string>();
  for (const [index, [local, user]] of rows.entries()) {
    const learner = local.trim().toLowerCase();
    const prefix = "Match " + (index + 1) + " · ";
    if (!workspaceId.test(learner)) {
      return prefix + "Enter a workspace learner UUID.";
    }
    if (learners.has(learner))
      return prefix + "This learner already has a match.";
    if (
      !user ||
      user.trim() !== user ||
      /[\p{C}\p{Zl}\p{Zp}]|[^\S ]/u.test(user) ||
      [...user].length > 255
    ) {
      return (
        prefix +
        "Enter a printable LTI user ID of up to 255 characters without surrounding spaces."
      );
    }
    if (users.has(user))
      return prefix + "This LTI user ID already has a match.";
    learners.add(learner);
    users.add(user);
  }
  return "";
}

interface Props {
  open: boolean;
  onClose: () => void;
  connection?: Connection;
  initialConnector?: string;
  onSaved?: () => void;
}

export function ConnectionEditor({
  open,
  onClose,
  connection,
  initialConnector = "",
  onSaved,
}: Props) {
  const catalogue = useSWR<{ connectors: ConnectorDescription[] }>(
    open ? "/connectors/" : null,
    fetcher,
  );
  const action = useAction<unknown>();
  const [error, setError] = useState<unknown>(null);

  const [query, setQuery] = useState("");
  const [connector, setConnector] = useState(
    connection?.connector ?? initialConnector,
  );
  const [label, setLabel] = useState(connection?.label ?? "");
  const [active, setActive] = useState(connection?.is_active ?? true);
  const [config, setConfig] = useState<Record<string, unknown>>(() => {
    const masked = new Set(connection?.capabilities?.secret_config ?? []);
    return Object.fromEntries(
      Object.entries(connection?.config ?? {}).filter(
        ([key]) => !masked.has(key),
      ),
    );
  });
  const [limited, setLimited] = useState(
    () =>
      Array.isArray(config.delivery_assignments) &&
      config.delivery_assignments.length > 0,
  );
  const selectedIds = Array.isArray(config.delivery_assignments)
    ? config.delivery_assignments.map(String)
    : [];
  const [assignmentQuery, setAssignmentQuery] = useState("");
  const [mapping, setMapping] = useState<[string, string][]>(() =>
    Object.entries(connection?.assignment_map ?? {}),
  );
  const [roster, setRoster] = useState<Match[]>(() => {
    const saved = config.learner_map;
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return [];
    return Object.entries(saved).map<Match>(([local, remote]) => [
      local,
      String(remote),
    ]);
  });
  const [rosterChanged, setRosterChanged] = useState(false);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [events, setEvents] = useState<string[]>(
    connection?.subscribed_events ?? [],
  );

  const chosen = useMemo(
    () => catalogue.data?.connectors.find((c) => c.name === connector),
    [catalogue.data, connector],
  );

  const search = query.trim().toLowerCase();
  const matches = (catalogue.data?.connectors ?? []).filter((item) =>
    [item.name, item.title, ...item.events].some((field) =>
      field.toLowerCase().includes(search),
    ),
  );
  const options =
    chosen && !matches.includes(chosen) ? [chosen, ...matches] : matches;
  const editing = Boolean(connection);
  const s3 = connector === "s3";
  const sourceErrors: Record<string, string[]> = s3 ? s3Errors(config) : {};
  const lti = connector === "lti_ags";
  const fixed = !!chosen?.required_config?.includes("delivery_learner_id");
  const localId =
    typeof config.delivery_learner_id === "string"
      ? config.delivery_learner_id.trim().toLowerCase()
      : "";
  const telegram = connector === "telegram" || connector === "telegram_bot";
  const google =
    connector === "google_drive" || connector === "google_classroom";
  const secretKeys = chosen?.secret_config ?? [];
  const plainKeys = (chosen?.required_config ?? []).filter(
    (key) =>
      !secretKeys.includes(key) &&
      !(s3 && s3Fields.some((field) => field.key === key)) &&
      key !== "learner_map" &&
      key !== "delivery_learner_id" &&
      key !== "delivery_assignments",
  );
  const recipient = fixed && plainKeys.find((key) => recipientLabels[key]);
  const credential = (key: string) =>
    Boolean(secrets[key]?.trim() || connection?.credential_keys?.includes(key));
  const googleProblem =
    google &&
    !credential("access_token") &&
    !(
      credential("refresh_token") &&
      credential("client_id") &&
      credential("client_secret")
    );
  const missingBotToken =
    telegram && !credential("bot_token") && !connection?.config.bot_token;
  const sendingGrades = lti && events.includes("grade.released");
  const matchIssue = lti ? rosterProblem(roster, sendingGrades) : "";
  const invalidKey =
    lti &&
    !!secrets.private_key &&
    !/^-----BEGIN (RSA )?PRIVATE KEY-----\r?\n[A-Za-z0-9+/=\r\n]+\r?\n-----END \1PRIVATE KEY-----$/.test(
      secrets.private_key.trim(),
    );

  const assignments = useSettingsList<Assignment>(
    open && (chosen?.is_source || chosen?.is_sink) ? "/assignments/" : null,
  );
  const slugs = assignments.data?.results ?? [];
  const gradebookAssignment = selectedIds.length === 1 ? selectedIds[0] : "";
  const unavailableAssignment =
    !!gradebookAssignment &&
    !!assignments.data &&
    !slugs.some((item) => item.id === gradebookAssignment);
  const needsDestinations =
    fixed || lti
      ? (fixed || sendingGrades) &&
        (!workspaceId.test(gradebookAssignment) || unavailableAssignment)
      : chosen?.is_sink && limited && !selectedIds.length;
  const problem =
    chosen?.is_source &&
    mapping.length > 0 &&
    (mapping.some(([ref, slug]) => !ref.trim() || !slug)
      ? "Each mapping needs a platform reference and an assignment."
      : new Set(mapping.map(([ref]) => ref.trim())).size !== mapping.length
        ? "Use each platform reference only once."
        : "");

  const blocked =
    action.busy ||
    !chosen ||
    !label.trim() ||
    (s3 &&
      (!String(config.bucket ?? "").trim() ||
        !config.default_assignment ||
        !credential("access_key_id") ||
        !credential("secret_access_key") ||
        Object.keys(sourceErrors).length > 0)) ||
    !!problem ||
    !!needsDestinations ||
    (fixed && !workspaceId.test(localId)) ||
    !!matchIssue ||
    googleProblem ||
    missingBotToken ||
    invalidKey ||
    (lti && !credential("private_key"));

  async function save() {
    if (blocked) return;
    setError(null);
    const settings = Object.fromEntries(
      Object.entries(config).filter(
        ([key]) => !secretKeys.includes(key) && !(lti && key === "learner_map"),
      ),
    );
    if (s3) {
      settings.bucket = String(config.bucket).trim();
      settings.region = String(config.region ?? "").trim() || "us-east-1";
      if (config.endpoint_url !== undefined)
        settings.endpoint_url = String(config.endpoint_url).trim();
    }
    if (telegram && typeof settings.notify_chat_id === "string") {
      settings.notify_chat_id = settings.notify_chat_id.trim();
    }
    if (fixed) {
      settings.delivery_learner_id = localId;
      settings.delivery_assignments = [gradebookAssignment];
    }
    if (lti && rosterChanged) {
      settings.learner_map = Object.fromEntries(
        roster.map(([local, remote]) => [local.trim().toLowerCase(), remote]),
      );
    }
    const body = {
      connector,
      label,
      is_active: active,
      config: settings,
      subscribed_events: events,
      ...(chosen?.is_source
        ? {
            assignment_map: Object.fromEntries(
              mapping.map(([ref, slug]) => [ref.trim(), slug]),
            ),
          }
        : {}),
      credentials: Object.fromEntries(
        Object.entries(secrets).filter(
          ([key, value]) => secretKeys.includes(key) && value.trim() !== "",
        ),
      ),
    };

    const result = await action.run(
      () =>
        editing
          ? api.updateConnection(connection!.id, body)
          : api.createConnection(body),
      {
        success: editing ? "Connection saved." : "Connection added.",
        failure: editing ? "Could not save it" : "Could not add it",
        revalidate: [(key) => key.startsWith("/connections/")],
        onError: setError,
      },
    );
    if (result) {
      onClose();
      onSaved?.();
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      variant="sheet"
      size="md"
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title={editing ? `Edit ${connection!.label}` : "Add a connection"}
      description={
        editing
          ? "Secrets are never shown. Leave one blank to keep it as it is."
          : "Choose a platform, then set where submissions or results should go."
      }
      footer={
        <div className="flex items-center gap-2">
          <Button tone="quiet" onClick={onClose} disabled={action.busy}>
            Cancel
          </Button>
          <Button tone="primary" onClick={save} disabled={blocked}>
            {action.busy ? "Saving…" : editing ? "Save changes" : "Add"}
          </Button>
        </div>
      }
    >
      <fieldset
        aria-label="Connection details"
        className="min-w-0 space-y-4 [overflow-wrap:anywhere]"
        disabled={action.busy}
      >
        <FormErrors error={error} />
        {catalogue.error && <ErrorNote error={catalogue.error} />}
        {!editing && (
          <Field
            label="Find a connector"
            hint={
              <span role="status">
                {catalogue.isLoading
                  ? "Loading connectors…"
                  : matches.length
                    ? `${matches.length} ${matches.length === 1 ? "match" : "matches"} · Choose a platform below`
                    : "No matches. Try a different name or event."}
              </span>
            }
          >
            {(props) => (
              <TextInput
                {...props}
                type="search"
                autoComplete="off"
                value={query}
                placeholder="Name or event, e.g. grade.released"
                onChange={(event) => setQuery(event.target.value)}
              />
            )}
          </Field>
        )}

        <Field
          label="Platform"
          errors={fieldErrors(error, "connector")}
          hint={
            editing
              ? "Create a separate connection to use a different platform."
              : chosen
                ? [
                    chosen.is_source && "pulls submissions in",
                    chosen.is_sink && "pushes results out",
                    chosen.supports_webhook && "accepts webhooks",
                  ]
                    .filter(Boolean)
                    .join(" · ")
                : "Select a platform from the catalog."
          }
        >
          {(props) => (
            <SelectInput
              {...props}
              value={connector}
              disabled={editing}
              onChange={(event) => {
                setConnector(event.target.value);
                setQuery("");
                setError(null);
                setConfig({});
                setMapping([]);
                setRoster([]);
                setRosterChanged(false);
                setLimited(false);
                setAssignmentQuery("");
                setSecrets({});
                setEvents([]);
              }}
            >
              <option value="">Choose one…</option>
              {options.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.title}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>

        <Field
          label="Label"
          errors={fieldErrors(error, "label")}
          hint="Use a name your team will recognize. Each platform needs unique labels."
        >
          {(props) => (
            <TextInput
              {...props}
              value={label}
              placeholder="Autumn term, section B"
              onChange={(event) => setLabel(event.target.value)}
            />
          )}
        </Field>

        {s3 && chosen && (
          <section aria-label="Submission inbox" className="space-y-3">
            <h3 className="text-sm font-semibold">Submission inbox</h3>
            <p className="text-xs leading-5 text-ink-muted">
              Use a separate bucket and read-only account for incoming work.
              GradeLLM’s own storage bucket and access key are reserved.
            </p>
            {s3Fields.map(({ key, label, placeholder, hint }) => (
              <Field
                key={key}
                label={label}
                hint={hint}
                errors={sourceErrors[key]}
              >
                {(props) => (
                  <TextInput
                    {...props}
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    type={key === "endpoint_url" ? "url" : "text"}
                    required={key === "bucket"}
                    placeholder={placeholder}
                    value={String(config[key] ?? "")}
                    onChange={(event) =>
                      setConfig({ ...config, [key]: event.target.value })
                    }
                  />
                )}
              </Field>
            ))}
            <p className="text-xs leading-5 text-ink-muted">
              Use one complete folder per learner. With prefix{" "}
              <code>week1/</code>, <code>week1/student-42/main.py</code> belongs
              to student-42. Files directly under the prefix form one shared
              submission. Later syncs skip folders already imported.
            </p>
          </section>
        )}

        {plainKeys.length > 0 && (
          <div className="space-y-3">
            <p className="label">Configuration</p>
            {plainKeys.map((key) => (
              <Field
                key={key}
                label={
                  key === recipient
                    ? recipientLabels[key]
                    : key === "assignment_id"
                      ? "External assignment ID"
                      : key.replace(/_/g, " ")
                }
                hint={
                  key === recipient
                    ? "Use the destination from the course platform. Choose the matching GradeLLM learner below."
                    : key === "assignment_id" &&
                        ["canvas", "moodle"].includes(connector)
                      ? "Use the assignment ID from the course platform. Select the local assignment under Incoming submissions."
                      : key === "lineitem_url" && lti
                        ? "Use the HTTPS URL of one gradebook line item."
                        : key === "token_url" && lti
                          ? "Use the OAuth token endpoint from your LTI registration."
                          : key === "endpoint_url"
                            ? {
                                loki: "Use the Loki push endpoint ending in /loki/api/v1/push with bearer authentication.",
                                new_relic_logs:
                                  "Use your region's HTTPS Log API endpoint ending in /log/v1.",
                                splunk_hec:
                                  "Use the full HTTPS collector URL ending in /services/collector/event.",
                                windmill:
                                  "Use the full asynchronous run URL for your script or flow.",
                                ntfy: "Enter the ntfy server root. Set the topic separately.",
                                gotify:
                                  "Enter the Gotify server root. GradeLLM appends /message.",
                                cloudevents:
                                  "Enter the full URL that accepts structured CloudEvents JSON.",
                              }[connector]
                            : undefined
                }
                errors={fieldErrors(error, "config")}
              >
                {(props) => (
                  <TextInput
                    {...props}
                    value={String(config[key] ?? "")}
                    onChange={(event) =>
                      setConfig({ ...config, [key]: event.target.value })
                    }
                  />
                )}
              </Field>
            ))}
          </div>
        )}

        {telegram &&
          !plainKeys.includes("notify_chat_id") &&
          !secretKeys.includes("notify_chat_id") && (
            <Field
              label="Notification chat ID"
              hint="Optional. Enter the Telegram chat ID for notifications without a recipient. Use a private chat if you send scores."
            >
              {(props) => (
                <TextInput
                  {...props}
                  autoComplete="off"
                  value={String(config.notify_chat_id ?? "")}
                  onChange={(event) =>
                    setConfig({ ...config, notify_chat_id: event.target.value })
                  }
                />
              )}
            </Field>
          )}

        {secretKeys.length > 0 && (
          <div className="space-y-3">
            <p className="label">Credentials</p>
            {s3 && (
              <p className="text-xs leading-5 text-ink-muted">
                Both keys are required. Grant the source account only ListBucket
                for the intake prefix and GetObject for the files inside it.
              </p>
            )}
            {google && (
              <p className="text-xs leading-5 text-ink-muted">
                Enter an access token for temporary access. For automatic
                renewal, provide a refresh token, client ID and client secret
                together.
              </p>
            )}
            {secretKeys.map((key) => {
              const isSet = connection?.credential_keys?.includes(key);
              if (lti && key === "private_key") {
                const stage = (value: string) =>
                  setSecrets({ ...secrets, private_key: value.trim() });
                return (
                  <Field
                    key={key}
                    label="RSA private key"
                    hint={
                      isSet
                        ? "A key is saved. Leave this blank to keep it."
                        : "Required. Paste the complete unencrypted PEM key, including the BEGIN and END lines."
                    }
                    errors={
                      invalidKey
                        ? [
                            "Paste a multiline PEM private key with matching BEGIN and END lines.",
                          ]
                        : undefined
                    }
                  >
                    {(props) => (
                      <>
                        <TextArea
                          {...props}
                          rows={2}
                          autoComplete="off"
                          spellCheck={false}
                          autoCapitalize="none"
                          placeholder={
                            secrets.private_key
                              ? "Paste a different key to replace it"
                              : "Paste PEM private key"
                          }
                          value=""
                          onPaste={(event) => {
                            event.preventDefault();
                            stage(event.clipboardData.getData("text/plain"));
                          }}
                          onChange={(event) => stage(event.target.value)}
                        />
                        {secrets.private_key && (
                          <div
                            role="status"
                            className="mt-1 flex flex-wrap items-center gap-2 text-xs"
                          >
                            {!invalidKey && <span>New key ready to save.</span>}
                            <button
                              type="button"
                              className="py-1 text-accent underline"
                              onClick={() => stage("")}
                            >
                              Discard pasted key
                            </button>
                          </div>
                        )}
                      </>
                    )}
                  </Field>
                );
              }
              const help =
                lti && key === "key_id"
                  ? "Optional. Defaults to gradellm."
                  : lti && key === "deployment_id"
                    ? "Optional. Use the deployment ID from your LTI registration."
                    : telegram && key === "bot_token"
                      ? "Required. Use the token for this Telegram bot."
                      : telegram && key === "webhook_secret"
                        ? "Use the same secret when configuring your Telegram webhook."
                        : "Stored apart from the configuration and never read back.";
              return (
                <Field
                  key={key}
                  label={
                    s3 && key === "access_key_id"
                      ? "Access key ID"
                      : s3 && key === "secret_access_key"
                        ? "Secret access key"
                        : key.replace(/_/g, " ")
                  }
                  errors={fieldErrors(error, "credentials")}
                  hint={
                    isSet
                      ? "Set. Type a new value to replace it, or leave blank to keep it."
                      : help
                  }
                >
                  {(props) => (
                    <TextInput
                      {...props}
                      type="password"
                      autoComplete="new-password"
                      required={s3 && !isSet}
                      value={secrets[key] ?? ""}
                      placeholder={isSet ? "••••••••" : ""}
                      onChange={(event) =>
                        setSecrets({ ...secrets, [key]: event.target.value })
                      }
                    />
                  )}
                </Field>
              );
            })}
            {googleProblem && (
              <p role="status" className="text-xs text-warn">
                {credential("refresh_token")
                  ? "Add the matching client ID and client secret to renew access."
                  : "Provide an access token or complete the three renewal fields."}
              </p>
            )}
          </div>
        )}

        {chosen?.is_source && (
          <section className="space-y-3 rounded-lg border border-line p-3">
            <h3 className="text-sm font-semibold">Incoming submissions</h3>
            {assignments.error && <ErrorNote error={assignments.error} />}
            <Field
              label="Default assignment"
              hint={
                s3
                  ? "Required. Choose where to import these folders. After saving, use Check source before Sync now."
                  : ["github", "gitlab", "bitbucket"].includes(connector)
                    ? "Choose the local assignment for repository imports without a matching reference."
                    : "Submissions without a matching platform reference go here. Leave blank to skip them."
              }
            >
              {(props) => (
                <SelectInput
                  {...props}
                  required={s3}
                  disabled={assignments.isLoading || !!assignments.error}
                  value={String(config.default_assignment ?? "")}
                  onChange={(event) =>
                    setConfig({
                      ...config,
                      default_assignment: event.target.value,
                    })
                  }
                >
                  <option value="">
                    {assignments.isLoading
                      ? "Loading assignments…"
                      : s3
                        ? "Choose an assignment"
                        : "Skip unmatched submissions"}
                  </option>
                  <AssignmentOptions
                    items={slugs}
                    selected={String(config.default_assignment ?? "")}
                  />
                </SelectInput>
              )}
            </Field>
            {mapping.map(([ref, slug], index) => (
              <div
                key={index}
                className="grid min-w-0 items-center gap-2 rounded-md bg-surface-muted p-2 sm:grid-cols-[1fr_1fr_auto]"
              >
                <TextInput
                  aria-label={"Platform reference " + (index + 1)}
                  placeholder="Platform reference"
                  value={ref}
                  onChange={(event) =>
                    setMapping(
                      mapping.map((pair, i) =>
                        i === index ? [event.target.value, slug] : pair,
                      ),
                    )
                  }
                />
                <SelectInput
                  aria-label={"Mapped assignment " + (index + 1)}
                  value={slug}
                  onChange={(event) =>
                    setMapping(
                      mapping.map((pair, i) =>
                        i === index ? [ref, event.target.value] : pair,
                      ),
                    )
                  }
                >
                  <option value="">Choose assignment</option>
                  <AssignmentOptions items={slugs} selected={slug} />
                </SelectInput>
                <button
                  type="button"
                  aria-label={"Remove mapping " + (index + 1)}
                  className="justify-self-start rounded-md p-2 text-bad hover:bg-bad-soft"
                  onClick={() =>
                    setMapping(mapping.filter((_, i) => i !== index))
                  }
                >
                  <Icon name="trash" size={16} />
                </button>
              </div>
            ))}
            {problem && <p className="text-xs text-bad">{problem}</p>}
            {!s3 && (
              <Button
                disabled={!slugs.length}
                onClick={() => setMapping([...mapping, ["", ""]])}
              >
                <Icon name="plus" size={15} /> Map a platform reference
              </Button>
            )}
            {!s3 && !config.default_assignment && mapping.length === 0 && (
              <p className="text-xs text-warn">
                Without a default or a mapping, incoming submissions will be
                skipped.
              </p>
            )}
            <Toggle
              label="Grade on import"
              hint="Queue a grading run for each imported submission."
              checked={config.auto_evaluate !== false}
              onChange={(value) =>
                setConfig({ ...config, auto_evaluate: value })
              }
            />
          </section>
        )}

        {(chosen?.events?.length ?? 0) > 0 && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-1">
              <p className="label">Send these events</p>
              <button
                type="button"
                className="py-1 text-xs font-medium text-accent hover:underline"
                onClick={() =>
                  setEvents(events.length ? [] : (chosen?.events ?? []))
                }
              >
                {events.length ? "Clear selection" : "Select all"}
              </button>
            </div>
            {(chosen?.events ?? []).map((event) => (
              <Toggle
                key={event}
                label={eventLabels[event] || event}
                hint={eventLabels[event] ? event : undefined}
                checked={events.includes(event)}
                onChange={(on) =>
                  setEvents(
                    on
                      ? [...events, event]
                      : events.filter((value) => value !== event),
                  )
                }
              />
            ))}
            {chosen?.is_sink && (lti || fixed) && (
              <section className="space-y-3 border-t border-line pt-3">
                <h3 className="text-sm font-semibold">
                  {lti ? "LTI gradebook" : "Grade recipient"}
                </h3>
                {fixed && (
                  <p className="text-xs leading-5 text-ink-muted">
                    Only released grades for this learner and assignment can
                    reach this destination. Use a separate connection for each
                    recipient.
                  </p>
                )}
                {assignments.error && <ErrorNote error={assignments.error} />}
                <Field
                  label="Gradebook assignment"
                  hint={
                    lti
                      ? "One GradeLLM assignment maps to one gradebook column. Use a separate connection for another column."
                      : "Choose the task in this workspace that matches the remote activity."
                  }
                  errors={
                    unavailableAssignment
                      ? [
                          "The saved assignment is unavailable. Choose a replacement.",
                        ]
                      : needsDestinations && (!fixed || editing)
                        ? ["Choose one assignment to send released grades."]
                        : undefined
                  }
                >
                  {(props) =>
                    fixed && assignments.error ? (
                      <TextInput
                        {...props}
                        placeholder="Assignment UUID"
                        autoComplete="off"
                        spellCheck={false}
                        value={gradebookAssignment}
                        onChange={(event) =>
                          setConfig({
                            ...config,
                            delivery_assignments: [
                              event.target.value.trim().toLowerCase(),
                            ],
                          })
                        }
                      />
                    ) : (
                      <SelectInput
                        {...props}
                        value={gradebookAssignment}
                        disabled={assignments.isLoading || !!assignments.error}
                        onChange={(event) =>
                          setConfig({
                            ...config,
                            delivery_assignments: event.target.value
                              ? [event.target.value]
                              : [],
                          })
                        }
                      >
                        <option value="">
                          {assignments.isLoading
                            ? "Loading assignments…"
                            : slugs.length
                              ? "Choose one assignment"
                              : "Create an assignment first"}
                        </option>
                        {selectedIds.length === 1 &&
                          !slugs.some((a) => a.id === selectedIds[0]) && (
                            <option value={selectedIds[0]}>
                              Unavailable assignment ·{" "}
                              {selectedIds[0].slice(0, 8)}
                            </option>
                          )}
                        {slugs.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.title} · {item.slug}
                          </option>
                        ))}
                      </SelectInput>
                    )
                  }
                </Field>
                {fixed ? (
                  <GradeRecipient
                    key={connector}
                    id={localId}
                    label={
                      recipient ? recipientLabels[recipient] : "Destination"
                    }
                    destination={
                      recipient ? String(config[recipient] ?? "") : ""
                    }
                    onChange={(id) =>
                      setConfig({ ...config, delivery_learner_id: id })
                    }
                  />
                ) : (
                  <LearnerMatches
                    rows={roster}
                    problem={matchIssue}
                    onChange={(rows) => {
                      setRoster(rows);
                      setRosterChanged(true);
                    }}
                  />
                )}
              </section>
            )}
            {chosen?.is_sink && !lti && !fixed && (
              <div className="space-y-3 border-t border-line pt-3">
                <Field
                  label="Send results for"
                  hint="Only events for these assignments will reach this destination."
                >
                  {(props) => (
                    <SelectInput
                      {...props}
                      value={limited ? "selected" : "all"}
                      onChange={(e) => {
                        const scope = e.target.value === "selected";
                        setLimited(scope);
                        if (!scope)
                          setConfig({ ...config, delivery_assignments: [] });
                      }}
                    >
                      <option value="all">
                        All assignments in this workspace
                      </option>
                      <option value="selected">
                        Selected assignments only
                      </option>
                    </SelectInput>
                  )}
                </Field>
                {limited && (
                  <>
                    {assignments.error && (
                      <ErrorNote error={assignments.error} />
                    )}
                    {slugs.length > 6 && (
                      <TextInput
                        type="search"
                        aria-label="Find assignments"
                        value={assignmentQuery}
                        onChange={(e) => setAssignmentQuery(e.target.value)}
                        placeholder="Find an assignment"
                      />
                    )}
                    <div
                      role="group"
                      aria-label="Delivery assignments"
                      className="max-h-56 space-y-3 overflow-y-auto rounded-md border border-line p-3"
                    >
                      {assignments.isLoading ? (
                        <p className="text-xs">Loading assignments…</p>
                      ) : !slugs.length ? (
                        <p className="text-xs">Create an assignment first.</p>
                      ) : (
                        slugs
                          .filter((a) =>
                            (a.title + " " + a.slug)
                              .toLowerCase()
                              .includes(assignmentQuery.trim().toLowerCase()),
                          )
                          .map((a) => (
                            <Toggle
                              key={a.id}
                              label={a.title}
                              hint={a.slug}
                              checked={selectedIds.includes(a.id)}
                              onChange={(on) =>
                                setConfig({
                                  ...config,
                                  delivery_assignments: on
                                    ? [...selectedIds, a.id]
                                    : selectedIds.filter((id) => id !== a.id),
                                })
                              }
                            />
                          ))
                      )}
                      {assignmentQuery &&
                        !slugs.some((a) =>
                          (a.title + " " + a.slug)
                            .toLowerCase()
                            .includes(assignmentQuery.trim().toLowerCase()),
                        ) && (
                          <p className="text-xs text-ink-muted">
                            No matches. Try a different search.
                          </p>
                        )}
                    </div>
                    {selectedIds
                      .filter(
                        (id) =>
                          !assignments.isLoading &&
                          !assignments.error &&
                          !slugs.some((a) => a.id === id),
                      )
                      .map((id) => (
                        <Button
                          key={id}
                          onClick={() =>
                            setConfig({
                              ...config,
                              delivery_assignments: selectedIds.filter(
                                (i) => i !== id,
                              ),
                            })
                          }
                        >
                          Remove unavailable assignment · {id.slice(0, 8)}
                        </Button>
                      ))}
                    <p role="status" className="text-xs text-ink-muted">
                      {selectedIds.length
                        ? selectedIds.length + " selected"
                        : "Select at least one assignment to save."}
                    </p>
                  </>
                )}
                {events.includes("grade.released") && (
                  <p className="flex items-start gap-2 text-xs leading-5 text-ink-muted">
                    <Icon name="info" className="mt-0.5 shrink-0" size={14} />
                    This destination can receive scores after release. Choose a
                    private channel or gradebook.
                  </p>
                )}
              </div>
            )}
            {events.length === 0 && (
              <p className="text-xs text-ink-muted">
                Select an event to start sending updates.
              </p>
            )}
          </div>
        )}

        <Toggle
          label="Active"
          checked={active}
          onChange={setActive}
          hint="Turn off to pause polling and delivery."
        />
      </fieldset>
    </Dialog>
  );
}

function useLearnerAccess() {
  const me = useSWR<Me>("/me/", fetcher);
  const grants = me.data?.permissions ?? me.data?.scopes ?? [];
  return (
    !me.error && (grants.includes("*") || grants.includes("submission.read"))
  );
}

function learnerTitle(learner: LearnerRow) {
  return (
    [learner.display_name, learner.email].filter(Boolean).join(" · ") ||
    learner.id
  );
}

function GradeRecipient({
  id,
  label,
  destination,
  onChange,
}: {
  id: string;
  label: string;
  destination: string;
  onChange: (id: string) => void;
}) {
  const canSearch = useLearnerAccess();
  const selected = useSWR<LearnerRow>(
    canSearch && workspaceId.test(id) ? `/learners/${id}/` : null,
    fetcher,
    { shouldRetryOnError: false },
  );
  return (
    <>
      {canSearch && (
        <LearnerSearch
          matched={new Set([id])}
          onSelect={(learner) => onChange(learner.id)}
        />
      )}
      <Field
        label="Workspace learner ID"
        hint={
          canSearch
            ? "Select a learner above or paste their GradeLLM UUID."
            : "Paste the learner’s GradeLLM UUID. Directory search requires submission read access."
        }
        errors={
          id && !workspaceId.test(id)
            ? ["Enter a workspace learner UUID."]
            : undefined
        }
      >
        {(props) => (
          <TextInput
            {...props}
            value={id}
            autoComplete="off"
            spellCheck={false}
            placeholder="Learner UUID"
            onChange={(event) => onChange(event.target.value)}
          />
        )}
      </Field>
      {workspaceId.test(id) && (
        <div
          className="border-s-2 border-line-strong ps-3 text-xs leading-5"
          role="status"
        >
          {selected.error ? (
            <p className="text-warn">
              Could not verify this learner. Check the workspace ID before
              saving.
            </p>
          ) : (
            <p className="font-medium">
              {selected.data
                ? learnerTitle(selected.data)
                : selected.isLoading
                  ? "Checking learner…"
                  : id}
            </p>
          )}
          <p className="text-ink-muted">
            {label} ·{" "}
            {destination.trim() || "Enter the platform destination above"}
          </p>
          <p>Verify that both records belong to the same person.</p>
        </div>
      )}
    </>
  );
}

function LearnerSearch({
  matched,
  onSelect,
}: {
  matched: Set<string>;
  onSelect: (learner: LearnerRow) => void;
}) {
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setTerm(search.trim()), 300);
    return () => clearTimeout(timer);
  }, [search]);
  const searching = term.length >= 2 && term === search.trim();
  const directory = useSWR<{ results: LearnerRow[]; next: string | null }>(
    searching
      ? "/learners/?pagination=cursor&ordering=id&page_size=10&search=" +
          encodeURIComponent(term)
      : null,
    fetcher,
  );
  return (
    <>
      <Field
        label="Find a learner"
        hint="Search by name or email using at least two characters."
      >
        {(props) => (
          <TextInput
            {...props}
            type="search"
            autoComplete="off"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        )}
      </Field>
      {searching && (
        <div className="space-y-1 text-xs" role="status">
          {directory.error
            ? "Search unavailable. Enter the learner UUID below."
            : !directory.data
              ? "Searching…"
              : !directory.data.results.length
                ? "No learners found. Try a different name or email."
                : directory.data.results.map((learner) => {
                    const title = learnerTitle(learner);
                    const exists = matched.has(learner.id);
                    return (
                      <button
                        type="button"
                        key={learner.id}
                        disabled={exists}
                        className="flex w-full items-center justify-between gap-2 rounded-md bg-surface-muted p-2 text-start enabled:hover:underline disabled:text-ink-muted"
                        onClick={() => {
                          onSelect(learner);
                          setSearch("");
                        }}
                      >
                        <span>
                          {title} · {learner.id.slice(0, 8)}
                        </span>
                        <span className="shrink-0 font-medium">
                          {exists ? "Matched" : "Use learner"}
                        </span>
                      </button>
                    );
                  })}
          {!directory.error && directory.data?.next && (
            <p>Showing ten matches. Refine your search for more.</p>
          )}
        </div>
      )}
    </>
  );
}

function LearnerMatches({
  rows,
  problem,
  onChange,
}: {
  rows: Match[];
  problem: string;
  onChange: (rows: Match[]) => void;
}) {
  const canSearch = useLearnerAccess();
  const [names, setNames] = useState<Record<string, string>>({});
  return (
    <div className="min-w-0 space-y-3">
      <h4 className="text-sm font-medium">Learner matches · {rows.length}</h4>
      <p className="text-xs leading-5 text-ink-muted">
        Pair each learner with the LTI user ID supplied by the platform.
        Unmatched learners’ scores stay in GradeLLM. Removing a match stops
        future delivery for that learner.
      </p>
      {canSearch && (
        <LearnerSearch
          matched={new Set(rows.map(([local]) => local.trim().toLowerCase()))}
          onSelect={(learner) => {
            onChange([...rows, [learner.id, ""]]);
            setNames({ ...names, [learner.id]: learnerTitle(learner) });
          }}
        />
      )}
      {rows.map(([local, remote], index) => (
        <fieldset
          key={index}
          className="min-w-0 space-y-2 rounded-md border border-line px-3 pb-3"
        >
          <legend className="max-w-full px-1 text-xs font-medium">
            Match {index + 1}
            {canSearch && names[local] ? " · " + names[local] : ""}
          </legend>
          <Field label={"Workspace learner ID " + (index + 1)}>
            {(props) => (
              <TextInput
                {...props}
                value={local}
                placeholder="Learner UUID"
                autoComplete="off"
                spellCheck={false}
                onChange={(event) =>
                  onChange(
                    rows.map((row, i) =>
                      i === index ? [event.target.value, remote] : row,
                    ),
                  )
                }
              />
            )}
          </Field>
          <Field label={"LTI user ID " + (index + 1)}>
            {(props) => (
              <TextInput
                {...props}
                value={remote}
                autoComplete="off"
                spellCheck={false}
                onChange={(event) =>
                  onChange(
                    rows.map((row, i) =>
                      i === index ? [local, event.target.value] : row,
                    ),
                  )
                }
              />
            )}
          </Field>
          <button
            type="button"
            className="inline-flex items-center gap-1 py-1 text-xs font-medium text-bad"
            aria-label={"Remove learner match " + (index + 1)}
            onClick={() => onChange(rows.filter((_, i) => i !== index))}
          >
            <Icon name="trash" size={14} /> Remove match
          </button>
        </fieldset>
      ))}
      <Button onClick={() => onChange([...rows, ["", ""]])}>
        <Icon name="plus" size={15} /> Match by learner ID
      </Button>
      {problem && (
        <p className="text-xs text-bad" role="status">
          {problem}
        </p>
      )}
    </div>
  );
}

function AssignmentOptions({
  items,
  selected,
}: {
  items: Assignment[];
  selected: string;
}) {
  return (
    <>
      {selected && !items.some((item) => item.slug === selected) && (
        <option value={selected}>{selected} (unavailable)</option>
      )}
      {items.map((item) => (
        <option key={item.slug} value={item.slug}>
          {item.title} · {item.slug}
        </option>
      ))}
    </>
  );
}

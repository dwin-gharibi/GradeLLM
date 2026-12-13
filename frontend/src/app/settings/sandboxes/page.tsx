"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  CirclePause,
  Cpu,
  LoaderCircle,
  MemoryStick,
  Plus,
  Search,
  SearchX,
  Terminal,
  Timer,
  PlugZap,
  UserPlus,
  UsersRound,
} from "lucide-react";
import useSWR from "swr";

import { PROVIDERS, ProviderMark } from "@/components/sandbox-provider";
import { ExtensionHeader } from "@/components/extension-header";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextInput,
  describeApiError,
  fieldErrors,
} from "@/components/panels/form";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import { fetcher, request, type Me, type SandboxProfile } from "@/lib/api";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";
import styles from "./sandboxes.module.css";

const PATH = "/sandbox-profiles/";
const REFRESH = [
  (key: string) => key.startsWith(PATH) || key.startsWith("/graders/"),
];
type Provider = SandboxProfile["provider"];

const LIMITS = [
  {
    name: "timeout_s",
    label: "Timeout (seconds)",
    min: 1,
    max: 3600,
    initial: 60,
  },
  { name: "memory_mb", label: "Memory (MB)", min: 64, max: 8192, initial: 512 },
  { name: "cpus", label: "CPU cores", min: 0.1, max: 8, initial: 0.5 },
  {
    name: "max_commands",
    label: "Command limit",
    min: 1,
    max: 200,
    initial: 20,
  },
] as const;

function stateOf(item: SandboxProfile) {
  if (!item.is_active) return "Paused";
  return item.configured ? "Configured" : "Needs setup";
}

export default function SandboxesPage() {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (key: string) =>
    permissions.includes("*") || permissions.includes(key);
  const manage = can("tenant.manage");
  const list = useSettingsList<SandboxProfile>(PATH);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [edit, setEdit] = useState<SandboxProfile | Provider | null>(null);
  if (list.error)
    return <ErrorNote error={list.error} onRetry={() => void list.mutate()} />;
  if (!list.data) return <Loading />;

  function clearFilters() {
    setStatus("");
    setQuery("");
  }

  const profiles = list.data.results;
  const visible = new Set(
    profiles.filter(
      (item) =>
        (!status || stateOf(item) === status) &&
        [item.title, PROVIDERS[item.provider].title, item.provider, item.target]
          .join(" ")
          .toLowerCase()
          .includes(query.trim().toLowerCase()),
    ),
  );
  return (
    <div className="mx-auto max-w-[1240px] space-y-5 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene="build"
        title="Sandboxes"
        actions={
          <>
            {manage && (
              <Button tone="primary" onClick={() => setEdit("docker")}>
                <Plus size={16} aria-hidden />
                New sandbox
              </Button>
            )}
            <Link href="/settings/graders" className={styles.link}>
              <UsersRound size={16} aria-hidden /> Grader agents
            </Link>
            <Link href="/docs/sandboxes" className={styles.link}>
              <BookOpen size={16} aria-hidden /> Sandbox guide
            </Link>
          </>
        }
      >
        <Link href="/settings" className="text-accent hover:underline">
          Settings
        </Link>
        {" · "}Give each reviewer a private session with its own time, memory
        and command limits.
      </ExtensionHeader>

      {profiles.length === 0 ? (
        <Card
          title={manage ? "Choose a provider" : "No named sandboxes"}
          subtitle={
            manage
              ? "Start with Docker or use a target ID from your deployment operator. Credentials stay on the worker."
              : "Reviewers can use the deployment default. Ask a workspace administrator to add a named sandbox."
          }
        >
          {manage && (
            <div className={styles.providers}>
              {(Object.keys(PROVIDERS) as Provider[]).map((provider) => (
                <button
                  key={provider}
                  type="button"
                  onClick={() => setEdit(provider)}
                  aria-haspopup="dialog"
                >
                  <ProviderMark provider={provider} />
                  <span>
                    <strong>{PROVIDERS[provider].title}</strong>
                    <span>{PROVIDERS[provider].hint}</span>
                  </span>
                  <ChevronRight size={16} aria-hidden />
                </button>
              ))}
            </div>
          )}
        </Card>
      ) : (
        <Card
          title={"Workspace sandboxes · " + profiles.length}
          subtitle={
            manage && profiles.some((item) => item.configured && item.is_active)
              ? "Check connection opens a temporary session, verifies files and runs a test command without student data."
              : "Configured means the deployment recognizes the target. Each reviewer starts a private session when needed."
          }
        >
          <div className={styles.filters}>
            <div className="relative min-w-0">
              <Search
                size={16}
                aria-hidden
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
              />
              <TextInput
                type="search"
                aria-label="Find sandboxes"
                placeholder="Search name, provider or target"
                value={query}
                className="ps-9"
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <SelectInput
              aria-label="Sandbox status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option value="">All statuses</option>
              <option>Configured</option>
              <option>Needs setup</option>
              <option>Paused</option>
            </SelectInput>
          </div>
          <ul hidden={!visible.size}>
            {profiles.map((item) => (
              <SandboxRow
                key={[
                  item.id,
                  item.title,
                  item.provider,
                  item.target,
                  item.is_active,
                  item.configured,
                  ...LIMITS.map(({ name }) => item[name]),
                ].join(":")}
                item={item}
                hidden={!visible.has(item)}
                canCreate={can("rubric.write")}
                onEdit={manage ? () => setEdit(item) : undefined}
              />
            ))}
          </ul>
          {!visible.size && (
            <div className="flex flex-wrap items-center gap-3 py-4 text-sm text-ink-muted">
              <SearchX size={18} aria-hidden />
              <span role="status">No sandboxes match these filters.</span>
              <button
                type="button"
                className={styles.link}
                onClick={clearFilters}
              >
                Clear filters
              </button>
            </div>
          )}
        </Card>
      )}

      {edit && (
        <SandboxEditor
          item={typeof edit === "string" ? undefined : edit}
          names={new Set(profiles.map((profile) => profile.title))}
          initialProvider={typeof edit === "string" ? edit : edit.provider}
          onClose={() => setEdit(null)}
          onSaved={() => {
            clearFilters();
            setEdit(null);
          }}
        />
      )}
    </div>
  );
}

type TargetReport = {
  status: "pending" | "passed" | "failed";
  detail: string;
  provider: string;
  elapsed_ms?: number;
};

type CheckResult = Pick<TargetReport, "detail" | "elapsed_ms"> & {
  status: TargetReport["status"] | "timeout" | "error";
};

const checkLabels = {
  pending: "Checking connection",
  passed: "Connection passed",
  failed: "Connection failed",
  timeout: "Check timed out",
  error: "Couldn’t verify connection",
};

function useConnectionCheck(path: string) {
  const [result, setResult] = useState<CheckResult | null>(null);
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => current.current?.abort(), []);

  async function start() {
    if (current.current) return;
    const controller = new AbortController();
    current.current = controller;
    const { signal } = controller;
    const timeout = window.setTimeout(() => {
      if (signal.aborted) return;
      controller.abort();
      setResult({
        status: "timeout",
        detail:
          "No final result after 150 seconds. Check that the grading worker is running before trying again.",
      });
    }, 150_000);

    setResult({
      status: "pending",
      detail: "Waiting for a worker to start a temporary session.",
    });
    try {
      const queued = await request<{ check_id: string; status: "pending" }>(
        path,
        {
          method: "POST",
          body: "{}",
          signal,
        },
      );
      if (!queued.check_id || queued.status !== "pending") {
        throw new Error("Missing connection check ID.");
      }
      const url = path + "?check_id=" + encodeURIComponent(queued.check_id);
      while (!signal.aborted) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        if (signal.aborted) return;
        const report = await request<TargetReport>(url, {
          cache: "no-store",
          signal,
        });
        if (signal.aborted) return;
        if (!["pending", "passed", "failed"].includes(report.status)) {
          throw new Error("Unexpected connection check response.");
        }
        setResult(report);
        if (report.status !== "pending") return;
      }
    } catch (error) {
      if (!signal.aborted) {
        setResult({ status: "error", detail: describeApiError(error).message });
      }
    } finally {
      window.clearTimeout(timeout);
      current.current = null;
    }
  }
  return { result, start };
}

function ConnectionReport({ result }: { result: CheckResult }) {
  const pending = result.status === "pending";
  const Icon = pending
    ? LoaderCircle
    : result.status === "passed"
      ? CheckCircle2
      : CircleAlert;
  return (
    <div className={styles.report} data-status={result.status}>
      <Icon
        size={16}
        aria-hidden
        className={pending ? "motion-safe:animate-spin" : undefined}
      />
      <div>
        <strong>{checkLabels[result.status]}</strong>
        {typeof result.elapsed_ms === "number" && (
          <span className="tabular-nums">
            {" "}
            · {result.elapsed_ms.toLocaleString()} ms
          </span>
        )}
        {result.detail && <p>{result.detail}</p>}
        {!pending && result.status !== "passed" && (
          <Link
            className="text-accent hover:underline"
            href="/docs/sandboxes#runner"
          >
            Check runner setup
          </Link>
        )}
      </div>
    </div>
  );
}

function SandboxRow({
  item,
  hidden,
  canCreate,
  onEdit,
}: {
  item: SandboxProfile;
  hidden: boolean;
  canCreate: boolean;
  onEdit?: () => void;
}) {
  const [confirm, setConfirm] = useState<"pause" | "delete" | null>(null);
  const action = useAction<unknown>();
  const path = PATH + item.id + "/";
  const deleting = confirm === "delete";
  const active = item.is_active;
  const assigned = item.assigned_count > 0;
  const check = useConnectionCheck(path + "check/");
  const checking = check.result?.status === "pending";
  const canCheck = Boolean(onEdit && item.configured && active);
  const Status = !active
    ? CirclePause
    : item.configured
      ? CheckCircle2
      : CircleAlert;

  async function change(remove = false) {
    await action.run(
      () =>
        request(
          path,
          remove
            ? { method: "DELETE" }
            : {
                method: "PATCH",
                body: JSON.stringify({ is_active: !active }),
              },
        ),
      {
        success: remove
          ? "Sandbox deleted."
          : active
            ? "Sandbox paused."
            : "Sandbox resumed.",
        failure: "Could not update the sandbox",
        revalidate: REFRESH,
        onDone: () => setConfirm(null),
      },
    );
  }

  return (
    <li className={styles.row} hidden={hidden}>
      <div className={styles.profile}>
        <ProviderMark provider={item.provider} />
        <div className="min-w-0">
          <div className={styles.name}>
            <h3>{item.title}</h3>
            <span
              className={
                !active
                  ? "text-ink-muted"
                  : item.configured
                    ? "text-ok"
                    : "text-warn"
              }
            >
              <Status size={14} aria-hidden />
              {stateOf(item)}
            </span>
          </div>
          <div className={styles.source}>
            <span>{PROVIDERS[item.provider].title}</span>
            <code dir="ltr">{item.target}</code>
            {assigned ? (
              <Link
                href="/settings/graders"
                className="inline-flex items-center gap-1 text-accent hover:underline"
              >
                {item.assigned_count}{" "}
                {item.assigned_count === 1 ? "reviewer" : "reviewers"}
                <ArrowUpRight size={14} aria-hidden />
              </Link>
            ) : (
              <span>No reviewers</span>
            )}
          </div>
        </div>
        <div className={styles.limits}>
          <span>
            <Timer aria-hidden size={14} />
            {item.timeout_s} sec
          </span>
          <span>
            <MemoryStick aria-hidden size={14} />
            {item.memory_mb} MB
          </span>
          <span>
            <Cpu aria-hidden size={14} />
            {item.cpus} CPU
          </span>
          <span>
            <Terminal aria-hidden size={14} />
            {item.max_commands}{" "}
            {item.max_commands === 1 ? "command" : "commands"}
          </span>
        </div>
        <div className={styles.actions}>
          {canCheck && (
            <Button
              disabled={checking || action.busy}
              onClick={() => void check.start()}
            >
              <PlugZap size={15} aria-hidden />
              {checking ? "Checking…" : "Check connection"}
            </Button>
          )}
          {canCreate && item.configured && active && (
            <Link
              href={"/settings/graders?newSandbox=" + item.id}
              className={styles.link}
            >
              <UserPlus size={15} aria-hidden />
              New reviewer
            </Link>
          )}
          {active && !item.configured && (
            <Link className={styles.link} href="/docs/sandboxes#runner">
              <BookOpen size={15} aria-hidden /> Set up target
            </Link>
          )}
          {onEdit && (
            <Menu
              label={"Actions for " + item.title}
              items={[
                {
                  id: "edit",
                  label: "Edit…",
                  run: onEdit,
                  disabled: action.busy,
                },
                {
                  id: "active",
                  label: active ? "Pause…" : "Resume",
                  disabled: action.busy,
                  run: () => {
                    action.clearError();
                    if (active) setConfirm("pause");
                    else void change();
                  },
                },
                {
                  id: "delete",
                  label: "Delete…",
                  tone: "danger",
                  disabled: assigned || action.busy,
                  disabledReason: assigned
                    ? "Reassign all reviewers before deleting this sandbox."
                    : undefined,
                  run: () => {
                    action.clearError();
                    setConfirm("delete");
                  },
                },
              ]}
            />
          )}
        </div>
      </div>
      {assigned && (!active || !item.configured) && (
        <p className="mt-2 text-[13px] text-warn">
          New investigations are blocked. Restore this sandbox or reassign its
          reviewers.
        </p>
      )}
      {canCheck && (
        <div role="status" aria-live="polite" aria-atomic="true">
          {check.result && <ConnectionReport result={check.result} />}
        </div>
      )}
      <ConfirmDialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        onConfirm={() => change(deleting)}
        busy={action.busy}
        tone="danger"
        title={(deleting ? "Delete " : "Pause ") + item.title + "?"}
        confirmLabel={deleting ? "Delete sandbox" : "Pause sandbox"}
        description={
          deleting
            ? "This removes the unused definition. The deployment target stays available."
            : "This prevents new assignments until you resume the sandbox."
        }
        consequence={
          !deleting && assigned
            ? "New investigations will be blocked for " +
              item.assigned_count +
              " assigned " +
              (item.assigned_count === 1 ? "reviewer." : "reviewers.")
            : undefined
        }
      >
        <FormErrors error={action.error} />
      </ConfirmDialog>
    </li>
  );
}

function SandboxEditor({
  item,
  names,
  initialProvider,
  onClose,
  onSaved,
}: {
  item?: SandboxProfile;
  names: Set<string>;
  initialProvider: Provider;
  onClose: () => void;
  onSaved: () => void;
}) {
  const id = useId();
  const [provider, setProvider] = useState(initialProvider);
  const [target, setTarget] = useState(item?.target ?? initialProvider);
  const [title, setTitle] = useState(item?.title);
  const base = PROVIDERS[provider].title + " runner";
  let suggested = base;
  for (let index = 2; names.has(suggested); index++)
    suggested = base + " " + index;
  const action = useAction<SandboxProfile>();
  const locked = Boolean(item?.assigned_count);
  const errors = (name: string) => fieldErrors(action.error, name);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = {
      title: String(form.get("title")).trim(),
      ...(!locked && { provider, target }),
      ...Object.fromEntries(
        LIMITS.map(({ name }) => [name, Number(form.get(name))]),
      ),
    };
    await action.run(
      () =>
        request<SandboxProfile>(item ? PATH + item.id + "/" : PATH, {
          method: item ? "PATCH" : "POST",
          body: JSON.stringify(payload),
        }),
      {
        success: item ? "Sandbox updated." : "Sandbox created.",
        failure: "Could not save the sandbox",
        revalidate: REFRESH,
        onDone: onSaved,
      },
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={item ? "Edit sandbox" : "New sandbox"}
      description="Define a runner and limits for private reviewer sessions."
      variant="sheet"
      size="lg"
      closeOnBackdrop={false}
      dismissable={!action.busy}
      footer={
        <>
          <Button onClick={onClose} disabled={action.busy}>
            Cancel
          </Button>
          <Button type="submit" form={id} tone="primary" disabled={action.busy}>
            {action.busy ? "Saving…" : item ? "Save changes" : "Create sandbox"}
          </Button>
        </>
      }
    >
      <form id={id} onSubmit={submit}>
        <fieldset
          disabled={action.busy}
          className="min-w-0 space-y-4 [overflow-wrap:anywhere]"
        >
          <FormErrors error={action.error} />
          <Field label="Sandbox name" errors={errors("title")}>
            {(props) => (
              <TextInput
                {...props}
                name="title"
                required
                maxLength={128}
                value={title ?? suggested}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Python coursework"
              />
            )}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Provider" errors={errors("provider")}>
              {(props) => (
                <SelectInput
                  {...props}
                  disabled={locked}
                  value={provider}
                  onChange={(event) => {
                    const value = event.target
                      .value as SandboxProfile["provider"];
                    setProvider(value);
                    setTarget(value === item?.provider ? item.target : value);
                  }}
                >
                  {Object.entries(PROVIDERS).map(([key, name]) => (
                    <option key={key} value={key}>
                      {name.title}
                    </option>
                  ))}
                </SelectInput>
              )}
            </Field>
            <Field label="Target ID" errors={errors("target")}>
              {(props) => (
                <TextInput
                  {...props}
                  value={target}
                  disabled={locked}
                  required
                  maxLength={64}
                  autoComplete="off"
                  spellCheck={false}
                  pattern={"[a-zA-Z0-9_\\-]+"}
                  title="Use letters, numbers, underscores and hyphens."
                  onChange={(event) => setTarget(event.target.value)}
                />
              )}
            </Field>
          </div>
          <div className={styles.setup}>
            <ProviderMark provider={provider} />
            <p>
              {locked
                ? "Reassign all reviewers to unlock the provider and target. Limit changes apply to future sessions."
                : provider === "docker" && target === "docker"
                  ? "The built-in Docker target uses the deployment’s Docker runner. The worker needs access to Docker."
                  : "Enter the target ID approved by the deployment operator. Keep URLs, tokens and keys out of this field. You can save now and assign reviewers once configured."}
            </p>
          </div>
          <div className="border-t border-line pt-4">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <Cpu size={16} className="text-ink-muted" aria-hidden /> Resource
              limits
            </h3>
            <p className="mb-3 text-[13px] text-ink-muted">
              The timeout applies to each command. Tighter deployment limits
              still apply.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              {LIMITS.map(({ name, label, min, max, initial }) => (
                <Field
                  key={name}
                  label={label}
                  errors={errors(name)}
                  hint={min + " to " + max}
                >
                  {(props) => (
                    <TextInput
                      {...props}
                      name={name}
                      type="number"
                      min={min}
                      max={max}
                      required
                      step={name === "cpus" ? "any" : 1}
                      defaultValue={item?.[name] ?? initial}
                    />
                  )}
                </Field>
              ))}
            </div>
          </div>
        </fieldset>
      </form>
    </Dialog>
  );
}

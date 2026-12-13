"use client";

import { useEffect, useId, useState } from "react";
import { Copy, KeyRound, Plus, Search } from "lucide-react";
import useSWR from "swr";
import { SceneExplorer } from "@/components/scene-explorer";
import { ErrorNote, Loading } from "@/components/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import { useToast } from "@/components/ui/toast";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";
import { fetcher, type Me, type RoleDescription } from "@/lib/api";
import { FormErrors, SelectInput, TextInput } from "@/components/panels/form";
import {
  BUDGET_WINDOWS,
  gateway,
  type IssuedKey,
  type VirtualKey,
} from "@/lib/gateway";
import { Models } from "./models";
import { Overview } from "./overview";
import { Ledger, type LedgerFilter, money } from "./ledger";
import { Permission, permissionList } from "../access/permissions";

const KEY_LISTS = [
  (key: string) =>
    key.startsWith("/spend/keys/") || key.startsWith("/api-keys/"),
];

const views = [
  {
    label: "Overview",
    scene: "metrics",
    id: "overview",
    description:
      "Track requests, cost and failures across the selected time period.",
  },
  {
    label: "Models",
    scene: "judge",
    id: "models",
    description:
      "Check which models are available and which still need credentials.",
  },
  {
    label: "Keys",
    scene: "access",
    id: "keys",
    description:
      "Choose permissions, set spending limits and manage credentials for each team.",
  },
  {
    label: "Ledger",
    scene: "trace",
    id: "ledger",
    description:
      "Find an individual request and check its response time, outcome and cost.",
  },
] as const;
type View = (typeof views)[number]["id"];

export default function GatewayPage() {
  const { data: me, error } = useSWR<Me>("/me/", fetcher);
  const canManage = (me?.permissions ?? me?.scopes ?? []).some(
    (p) => p === "*" || p === "tenant.manage",
  );
  const [view, setView] = useState<View>("overview");
  const [creating, setCreating] = useState(false);
  const [drill, setDrill] = useState<LedgerFilter | undefined>();
  const [period, setPeriod] = useState<"day" | "week" | "month">("day");

  useEffect(() => {
    function sync() {
      const target = views.find(
        (item) => item.id === window.location.hash.slice(1),
      );
      setView(target?.id ?? "overview");
      setCreating(false);
      setDrill(undefined);
    }
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const current = view === "keys" && !canManage ? "overview" : view;
  function open(next: View, filter?: LedgerFilter) {
    if (next !== current) window.history.pushState(null, "", "#" + next);
    setDrill(filter);
    setView(next);
  }

  if (error) return <ErrorNote error={error} />;
  if (!me) return <Loading />;
  return (
    <div className="min-w-0 [overflow-wrap:anywhere]">
      <header className="flex flex-wrap items-center justify-between gap-4 pb-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Model gateway
          </h1>
          <p className="mt-1 text-[13px] text-ink-muted">
            Check model availability, track costs and manage access.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            onClick={() => {
              open("keys");
              setCreating(true);
            }}
            className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-accent px-4 text-[13px] font-semibold text-white hover:brightness-110"
          >
            <Plus size={16} aria-hidden /> New key
          </button>
        )}
      </header>
      <div className="mb-6">
        <SceneExplorer
          title="Explore the gateway"
          label="Gateway views"
          current={current}
          onSelect={(id) => open(id)}
          items={views.filter((item) => canManage || item.id !== "keys")}
        />
      </div>
      {current === "overview" && (
        <Overview
          period={period}
          setPeriod={setPeriod}
          models={() => open("models")}
          keys={canManage ? () => open("keys") : undefined}
          ledger={(filter) => open("ledger", filter)}
        />
      )}
      {current === "models" && (
        <Models ledger={(filter) => open("ledger", filter)} />
      )}
      {current === "keys" && (
        <Keys
          operatorPermissions={me.permissions ?? me.scopes ?? []}
          creating={creating}
          setCreating={setCreating}
          ledger={(filter) => open("ledger", filter)}
        />
      )}
      {current === "ledger" && (
        <Ledger filter={drill} clear={() => setDrill(undefined)} />
      )}
    </div>
  );
}

function Keys({
  operatorPermissions,
  creating,
  setCreating,
  ledger,
}: {
  operatorPermissions: string[];
  creating: boolean;
  setCreating: (open: boolean) => void;
  ledger: (filter: LedgerFilter) => void;
}) {
  const [state, setState] = useState("");
  const keys = useSettingsList<VirtualKey>("/spend/keys/");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<VirtualKey | null>(null);
  const revoke = useAction<void>();
  const rows = keys.data?.results ?? [];
  const visible = rows.filter(
    (item) =>
      (!state || (state === "active") === item.is_enabled) &&
      [item.name, item.team, item.prefix, ...item.allowed_model_groups]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const groups = useSWR(
    creating || editing ? "/spend/model-groups/" : null,
    () => gateway.modelGroups(),
  );
  const [issued, setIssued] = useState<{ name: string; key: string } | null>(
    null,
  );
  const [revoking, setRevoking] = useState<VirtualKey | null>(null);
  const action = useAction<IssuedKey>();
  const toast = useToast();

  return (
    <>
      <section>
        <h2 className="text-lg font-semibold tracking-tight">Service keys</h2>
        <p className="mt-1 text-[13px] text-ink-muted">
          Give each team its own model access, spending cap and rate limits.
        </p>
        {rows.length > 0 && (
          <div className="my-4 flex flex-wrap items-center gap-3">
            <label className="relative flex-1 basis-56">
              <Search
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
                aria-hidden
                size={16}
              />
              <TextInput
                type="search"
                className="!ps-9"
                aria-label="Find a model key"
                placeholder="Search name, team, prefix or group"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <div className="min-w-36">
              <SelectInput
                aria-label="Filter keys"
                value={state}
                onChange={(e) => setState(e.target.value)}
              >
                <option value="">All keys ({rows.length})</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </SelectInput>
            </div>
          </div>
        )}
        {keys.error ? (
          <ErrorNote error={keys.error} />
        ) : !keys.data ? (
          <Loading />
        ) : visible.length === 0 ? (
          rows.length ? (
            <p className="py-5 text-sm text-ink-muted">
              No matching keys.{" "}
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() => {
                  setState("");
                  setQuery("");
                }}
              >
                Clear filters
              </button>
            </p>
          ) : (
            <div className="mt-6 flex flex-col items-center border-y border-line py-14 text-center">
              <KeyRound size={30} className="text-accent" aria-hidden />
              <h3 className="mt-4 font-semibold">
                Create your first service key
              </h3>
              <p className="mt-2 max-w-md text-sm leading-relaxed text-ink-muted">
                Give each team a separate key to track usage, limit model access
                and set a budget.
              </p>
              <button
                type="button"
                onClick={() => setCreating(true)}
                className="mt-4 inline-flex items-center gap-2 py-2 text-sm font-semibold text-accent hover:underline"
              >
                <Plus size={15} aria-hidden />
                Create a key
              </button>
            </div>
          )
        ) : (
          <ul className="divide-y divide-line border-y border-line">
            {visible.map((key) => (
              <li
                key={key.id}
                className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-2 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(9rem,auto)_auto] lg:grid-cols-[minmax(0,1fr)_minmax(9rem,auto)_minmax(9rem,auto)_auto]"
              >
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 text-[13px] font-medium text-ink">
                    {key.name}
                    <code className="font-mono text-[11px] text-ink-faint">
                      {key.prefix}…
                    </code>
                    {!key.is_enabled && (
                      <span className="delta bg-bad-soft text-bad">
                        {key.revoked_at
                          ? "revoked"
                          : key.disabled_at
                            ? "disabled"
                            : "expired"}
                      </span>
                    )}
                  </p>
                  <p className="mt-0.5 text-[11.5px] text-ink-muted">
                    {key.team && <span className="me-2">{key.team}</span>}
                    {key.allowed_model_groups.length > 0
                      ? key.allowed_model_groups.join(", ")
                      : "any model group"}
                    {" · "}
                    {key.scopes.includes("*")
                      ? "Full workspace access"
                      : key.scopes.length
                        ? `${key.scopes.length} API permission${key.scopes.length === 1 ? "" : "s"}`
                        : "No API permissions"}
                  </p>
                </div>
                <div className="col-start-1 text-[13px] tabular-nums sm:col-start-auto">
                  <span className="font-medium">
                    {money(key.spend?.cost_usd)}
                  </span>
                  <span className="text-ink-muted">
                    {" "}
                    {key.max_budget_usd != null
                      ? "of " + money(key.max_budget_usd)
                      : "· No cap"}
                  </span>
                  <p className="mt-1 text-xs text-ink-muted">
                    {key.budget_window === "total"
                      ? "Lifetime"
                      : "This " + key.budget_window}
                  </p>
                </div>
                <div className="col-start-1 text-xs tabular-nums text-ink-muted lg:col-start-auto">
                  {[
                    key.rpm_limit && key.rpm_limit.toLocaleString() + " rpm",
                    key.tpm_limit && key.tpm_limit.toLocaleString() + " tpm",
                  ]
                    .filter(Boolean)
                    .join(" · ") || "No rate limit"}
                </div>
                <div className="col-start-2 row-start-1 sm:col-start-3 lg:col-start-4">
                  <Menu
                    label={`Actions for ${key.name}`}
                    items={[
                      {
                        id: "usage",
                        label: "View calls",
                        run: () =>
                          ledger({ label: key.name, params: { key: key.id } }),
                      },
                      {
                        id: "edit",
                        label: "Edit limits",
                        disabled: !key.is_enabled,
                        run: () => setEditing(key),
                      },
                      {
                        id: "rotate",
                        disabled: !key.is_enabled || action.busy,
                        label: "Rotate",
                        hint: "Issue a replacement secret. The old one stops working immediately.",
                        run: async () => {
                          const result = await action.run(
                            () => gateway.rotateKey(key.id),
                            {
                              success: `${key.name} rotated.`,
                              failure: "Could not rotate this key",
                              revalidate: KEY_LISTS,
                            },
                          );
                          if (result)
                            setIssued({ name: key.name, key: result.secret });
                        },
                      },
                      {
                        id: "revoke",
                        label: key.is_enabled ? "Revoke" : "Revoked",
                        disabled: !key.is_enabled,
                        tone: "danger",
                        run: () => setRevoking(key),
                      },
                    ]}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {(creating || editing) && (
        <KeyDialog
          open
          operatorPermissions={operatorPermissions}
          existing={editing}
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
          groups={Object.keys(groups.data?.model_groups ?? {})}
          groupsLoading={groups.isLoading}
          groupError={groups.error}
          onCreated={(name, secret) => {
            setCreating(false);
            setIssued({ name, key: secret });
            setQuery("");
            setState("");
          }}
        />
      )}

      <Dialog
        open={issued !== null}
        onClose={() => setIssued(null)}
        dismissable={false}
        title={`${issued?.name} — copy this now`}
        description="Save the key in a secure place. This is the only time you can view it in full."
        size="md"
        footer={
          <button
            type="button"
            onClick={() => setIssued(null)}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white"
          >
            I have copied it
          </button>
        }
      >
        <code className="block break-all rounded-md border border-line bg-surface-sunken px-3 py-2.5 font-mono text-[12.5px] text-ink">
          {issued?.key}
        </code>
        <button
          type="button"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(issued?.key ?? "");
              toast.success("Copied.");
            } catch (error) {
              toast.error("Could not copy the service key", error);
            }
          }}
          className="mt-2 rounded-md border border-line bg-surface-muted px-2.5 py-1 text-[12px] font-medium text-ink transition-colors hover:border-line-strong"
        >
          <Copy className="me-1 inline" size={14} aria-hidden /> Copy
        </button>
      </Dialog>

      <ConfirmDialog
        open={revoking !== null}
        onClose={() => setRevoking(null)}
        busy={revoke.busy}
        tone="danger"
        title={`Revoke ${revoking?.name ?? ""}`}
        confirmLabel="Revoke"
        consequence="Requests using this key will fail immediately. The ledger keeps the spending history."
        requireTyping={revoking?.name}
        onConfirm={async () => {
          if (!revoking) return;
          await revoke.run(() => gateway.deleteKey(revoking.id), {
            success: `${revoking.name} revoked.`,
            failure: "Could not revoke this key",
            onDone: () => setRevoking(null),
            revalidate: KEY_LISTS,
          });
        }}
      />
    </>
  );
}

function KeyDialog({
  operatorPermissions,
  existing,
  open,
  onClose,
  groups,
  groupsLoading,
  groupError,
  onCreated,
}: {
  operatorPermissions: string[];
  existing: VirtualKey | null;
  open: boolean;
  onClose: () => void;
  groups: string[];
  groupsLoading: boolean;
  groupError: unknown;
  onCreated: (name: string, key: string) => void;
}) {
  const [name, setName] = useState(existing?.name ?? "");
  const [scopes, setScopes] = useState<string[]>([]);
  const unrestricted = operatorPermissions.includes("*");
  const roles = useSWR<{ roles: RoleDescription[] }>(
    !existing && unrestricted ? "/roles/" : null,
    fetcher,
  );
  const delegable = (
    unrestricted ? permissionList(roles.data?.roles ?? []) : operatorPermissions
  ).filter((scope) => scope !== "*" && !scope.endsWith("_own"));
  const staleScopes = scopes.some((scope) => !delegable.includes(scope));
  const [team, setTeam] = useState(existing?.team ?? "");
  const [budget, setBudget] = useState(existing?.max_budget_usd ?? "");
  const [budgetWindow, setBudgetWindow] = useState(
    existing?.budget_window ?? "month",
  );
  const [allowed, setAllowed] = useState<string[]>(
    existing?.allowed_model_groups ?? [],
  );
  const [rpm, setRpm] = useState(String(existing?.rpm_limit ?? ""));
  const [tpm, setTpm] = useState(String(existing?.tpm_limit ?? ""));
  const action = useAction<IssuedKey | VirtualKey>();
  const invalid =
    (budget && Number(budget) < 0) ||
    [rpm, tpm].some(
      (limit) =>
        limit !== "" && (!Number.isInteger(Number(limit)) || Number(limit) < 1),
    );

  function save() {
    if (!existing && staleScopes) return;
    const payload = {
      ...(!existing ? { scopes } : {}),
      name: name.trim(),
      team: team.trim(),
      max_budget_usd: budget || null,
      budget_window: budgetWindow,
      allowed_model_groups: allowed,
      rpm_limit: rpm ? Number(rpm) : null,
      tpm_limit: tpm ? Number(tpm) : null,
    };
    return action.run(
      () =>
        existing
          ? gateway.updateKey(existing.id, payload)
          : gateway.createKey(payload),
      {
        success: name.trim() + (existing ? " updated." : " created."),
        failure: "Could not save this key",
        revalidate: KEY_LISTS,
        onDone: (result) => {
          if ("secret" in result) onCreated(name.trim(), result.secret);
          else onClose();
        },
      },
    );
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title={existing ? "Edit limits" : "New key"}
      size="lg"
      description={
        existing
          ? "Editing limits keeps the key’s API permissions unchanged."
          : "Choose the API permissions this service needs. Blank limits leave usage subject to workspace and provider policies."
      }
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={action.busy}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={
              action.busy ||
              name.trim().length < 2 ||
              !!invalid ||
              (!existing &&
                (staleScopes || roles.isLoading || Boolean(roles.error)))
            }
            onClick={() => void save()}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white transition-all hover:brightness-110 disabled:pointer-events-none disabled:opacity-50"
          >
            {action.busy ? "Saving…" : existing ? "Save changes" : "Create"}
          </button>
        </>
      }
    >
      <FormErrors error={action.error} />
      {invalid && (
        <p role="alert" className="mb-2 text-sm text-bad">
          Enter a budget of zero or more. Rate limits must be whole numbers
          greater than zero.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name">
          {({ id }) => (
            <input
              id={id}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="COMP1010 marking"
              className={INPUT}
            />
          )}
        </Field>
        <Field label="Team">
          {({ id }) => (
            <input
              id={id}
              value={team}
              onChange={(event) => setTeam(event.target.value)}
              placeholder="School of Computing"
              className={INPUT}
            />
          )}
        </Field>
        <Field label="Budget (USD)">
          {({ id }) => (
            <input
              id={id}
              value={budget}
              onChange={(event) => setBudget(event.target.value)}
              type="number"
              step="0.01"
              min="0"
              placeholder="25.00"
              className={INPUT}
            />
          )}
        </Field>
        <Field label="Budget window">
          {({ id }) => (
            <select
              id={id}
              value={budgetWindow}
              onChange={(event) => setBudgetWindow(event.target.value)}
              className={INPUT}
            >
              {BUDGET_WINDOWS.map((option) => (
                <option key={option} value={option}>
                  {option === "total" ? "Lifetime" : "Per " + option}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Requests per minute">
          {({ id }) => (
            <input
              id={id}
              value={rpm}
              onChange={(event) => setRpm(event.target.value)}
              type="number"
              min="1"
              className={INPUT}
            />
          )}
        </Field>
        <Field label="Tokens per minute">
          {({ id }) => (
            <input
              id={id}
              value={tpm}
              onChange={(event) => setTpm(event.target.value)}
              type="number"
              min="1"
              className={INPUT}
            />
          )}
        </Field>
      </div>

      {!existing && (
        <fieldset className="mt-5 min-w-0" disabled={action.busy}>
          <legend className="label">
            API permissions · {scopes.length} selected
          </legend>
          {roles.error ? (
            <ErrorNote error={roles.error} />
          ) : roles.isLoading ? (
            <Loading label="Loading API permissions" />
          ) : staleScopes ? (
            <p role="alert" className="mt-1 text-sm text-bad">
              Your permissions changed. Close this dialog and choose permissions
              again.
            </p>
          ) : (
            <>
              <p className="mt-1 text-[13px] text-ink-muted" aria-live="polite">
                {scopes.length === 0
                  ? "No permissions selected. This key cannot start grading or read results."
                  : "Model groups limit which judges this key can use."}
              </p>
              <div className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
                {delegable.map((scope) => (
                  <label
                    key={scope}
                    className="flex min-w-0 cursor-pointer items-center gap-2 rounded-md px-2 py-1 hover:bg-surface-muted"
                  >
                    <input
                      type="checkbox"
                      checked={scopes.includes(scope)}
                      onChange={(event) => {
                        const checked = event.target.checked;
                        setScopes((current) =>
                          checked
                            ? [...current, scope]
                            : current.filter((item) => item !== scope),
                        );
                      }}
                      className="size-4 shrink-0 accent-[rgb(var(--accent))]"
                    />
                    <Permission id={scope} />
                  </label>
                ))}
              </div>
            </>
          )}
        </fieldset>
      )}
      <p className="label mt-4 pb-1.5">
        Model groups{" "}
        <span className="normal-case tracking-normal">
          (any, if none chosen)
        </span>
      </p>
      {groupsLoading && (
        <p className="text-sm text-ink-muted">Loading model groups…</p>
      )}
      {Boolean(groupError) && <ErrorNote error={groupError} />}
      <ul className="grid max-h-48 gap-1 overflow-y-auto sm:grid-cols-2">
        {Array.from(new Set([...groups, ...allowed])).map((group) => (
          <li key={group}>
            <label className="flex items-center gap-2 rounded-md px-2 py-1 text-[12.5px] hover:bg-surface-muted">
              <input
                type="checkbox"
                checked={allowed.includes(group)}
                onChange={(event) =>
                  setAllowed((current) =>
                    event.target.checked
                      ? [...current, group]
                      : current.filter((item) => item !== group),
                  )
                }
                className="h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
              />
              <span className="font-mono">{group}</span>
            </label>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

const INPUT =
  "w-full rounded-lg border border-line-strong bg-surface px-3 py-2.5 text-sm text-ink " +
  "outline-none transition-shadow focus:border-accent/60 focus:shadow-glow";

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (props: { id: string }) => React.ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium">
        {label}
      </label>
      <div className="mt-1">{children({ id })}</div>
      {hint && <p className="mt-1 text-[11px] text-ink-faint">{hint}</p>}
    </div>
  );
}

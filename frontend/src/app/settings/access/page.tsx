"use client";

import { SceneHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import { useSettingsList } from "@/lib/use-settings-list";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import clsx from "clsx";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  relativeTime,
} from "@/components/primitives";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextInput,
  Toggle,
  fieldErrors,
} from "@/components/panels/form";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import { useToast } from "@/components/ui/toast";
import {
  api,
  fetcher,
  type ApiKeyRecord,
  type Member,
  type RoleDescription,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";
import {
  Permission,
  RoleComparison,
  RolePreview,
  permissionList,
  permissionName,
} from "./permissions";

const REVALIDATE = [
  (key: string) =>
    key.startsWith("/members/") ||
    key.startsWith("/api-keys/") ||
    key.startsWith("/spend/keys/") ||
    key === "/me/" ||
    key === "/roles/",
];

export default function AccessPage() {
  const members = useSettingsList<Member>("/members/");
  const keys = useSettingsList<ApiKeyRecord>("/api-keys/");
  const [memberQuery, setMemberQuery] = useState("");
  const [keyQuery, setKeyQuery] = useState("");
  const roles = useSWR<{ roles: RoleDescription[]; your_rank: number }>(
    "/roles/",
    fetcher,
  );

  const [inviting, setInviting] = useState(false);
  const [issuing, setIssuing] = useState(false);
  const [showRevoked, setShowRevoked] = useState(false);

  const error = members.error ?? roles.error ?? keys.error;
  if (error) return <ErrorNote error={error} />;
  if (!members.data || !roles.data) return <Loading />;

  const grantable = roles.data.roles.filter(
    (role) => role.rank <= roles.data!.your_rank,
  );
  const allKeys = keys.data?.results ?? [];
  const live = allKeys.filter((record) => record.is_active);
  const revoked = allKeys.filter((record) => !record.is_active);
  const shown = (showRevoked ? allKeys : live).filter((record) =>
    [
      record.name,
      record.prefix,
      ...record.scopes,
      ...record.scopes.map(permissionName),
    ]
      .join(" ")
      .toLowerCase()
      .includes(keyQuery.trim().toLowerCase()),
  );
  const visible = members.data.results.filter((member) =>
    [member.email, member.username, member.role]
      .join(" ")
      .toLowerCase()
      .includes(memberQuery.trim().toLowerCase()),
  );

  return (
    <div className="space-y-6 [overflow-wrap:anywhere]">
      <SceneHeader scene="access">
        <h1 className="text-2xl font-semibold tracking-tight">Access</h1>
        <p className="mt-1 text-[13px] text-ink-muted">
          <Link
            href="/settings"
            className="text-accent underline underline-offset-2"
          >
            Settings
          </Link>{" "}
          · Manage organization members, roles and service account keys.
        </p>
      </SceneHeader>

      <Card
        title={`${members.data.count} member${members.data.count === 1 ? "" : "s"}`}
        subtitle="Open a member’s actions menu to change their role or remove access."
        action={
          <Button tone="primary" onClick={() => setInviting(true)}>
            <Icon name="plus" size={15} /> Add member
          </Button>
        }
      >
        <TextInput
          type="search"
          aria-label="Find a member"
          placeholder="Name, email or role"
          value={memberQuery}
          onChange={(event) => setMemberQuery(event.target.value)}
        />
        {visible.length === 0 ? (
          <Empty>
            {memberQuery ? "No matching members." : "No members yet."}
          </Empty>
        ) : (
          <ul className="divide-y divide-line">
            {visible.map((member) => (
              <MemberRow
                key={member.id}
                member={member}
                grantable={grantable}
              />
            ))}
          </ul>
        )}
      </Card>

      <Card
        title={`${live.length} active key${live.length === 1 ? "" : "s"}`}
        subtitle="Use service keys for connectors, scripts and automated jobs."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {revoked.length > 0 && (
              <button
                type="button"
                onClick={() => setShowRevoked((value) => !value)}
                aria-pressed={showRevoked}
                className="rounded-md border border-line bg-surface-muted px-2.5 py-1 text-[12px] text-ink-muted transition-colors hover:border-line-strong hover:text-ink"
              >
                {showRevoked ? "Hide" : "Show"} {revoked.length} revoked or
                expired
              </button>
            )}
            <Button tone="primary" onClick={() => setIssuing(true)}>
              <Icon name="key" size={15} /> Issue key
            </Button>
          </div>
        }
      >
        <TextInput
          type="search"
          aria-label="Find a service key"
          placeholder="Name, prefix or permission"
          value={keyQuery}
          onChange={(event) => setKeyQuery(event.target.value)}
        />
        {!keys.data ? (
          <Loading />
        ) : shown.length === 0 ? (
          <Empty>
            {keyQuery
              ? "No matching keys."
              : revoked.length > 0
                ? "All service keys have expired or been revoked."
                : "No service keys have been issued yet."}
          </Empty>
        ) : (
          <ul className="divide-y divide-line">
            {shown.map((record) => (
              <KeyRow key={record.id} record={record} />
            ))}
          </ul>
        )}
      </Card>

      <RoleComparison roles={roles.data.roles} rank={roles.data.your_rank} />

      {inviting && (
        <InviteDialog
          open
          onClose={() => setInviting(false)}
          grantable={grantable}
        />
      )}
      {issuing && (
        <IssueKeyDialog
          open
          grantable={grantable}
          onClose={() => setIssuing(false)}
        />
      )}
    </div>
  );
}

function MemberRow({
  member,
  grantable,
}: {
  member: Member;
  grantable: RoleDescription[];
}) {
  const action = useAction<unknown>();
  const [removing, setRemoving] = useState(false);
  const [reason, setReason] = useState<string | null>(null);

  const items = [
    ...grantable
      .filter((role) => role.value !== member.role)
      .map((role) => ({
        id: role.value,
        label: `Make ${role.label.toLowerCase()}`,
        hint: role.unrestricted
          ? "Full workspace access"
          : `${role.permissions.length} permissions`,
        run: async () => {
          setReason(null);
          await action.run(() => api.changeRole(member.id, role.value), {
            success: `${member.email} is now ${role.label.toLowerCase()}.`,
            failure: "Could not change the role",
            revalidate: REVALIDATE,
            onError: (error) => setReason(describe(error)),
          });
        },
      })),
    {
      id: "remove",
      label: "Remove from tenant…",
      tone: "danger" as const,
      run: () => setRemoving(true),
    },
  ];

  return (
    <li className="flex items-center gap-3 py-2.5">
      <span
        aria-hidden
        className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-accent/12 text-[11px] font-semibold text-accent"
      >
        {(member.email || "?").slice(0, 2).toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[13px]">
          {member.email || member.username}
        </p>
        <p className="text-[11.5px] text-ink-faint">
          {member.role} · joined {relativeTime(member.created_at)}
        </p>
        {reason && (
          <p role="alert" className="mt-1 text-[11.5px] text-bad">
            {reason}
          </p>
        )}
      </div>
      <Menu
        items={items}
        label={`Actions for ${member.email || member.username}`}
      />

      <ConfirmDialog
        open={removing}
        onClose={() => setRemoving(false)}
        tone="danger"
        confirmLabel="Remove"
        busy={action.busy}
        title={`Remove ${member.email}?`}
        description="They lose access to this workspace immediately."
        consequence="Their grade releases and previous overrides remain in the audit history."
        onConfirm={async () => {
          const done = await action.run(() => api.removeMember(member.id), {
            success: "Removed.",
            failure: "Could not remove this member",
            revalidate: REVALIDATE,
            onError: (error) => setReason(describe(error)),
          });
          setRemoving(false);
          if (done === null) return;
        }}
      />
    </li>
  );
}

function KeyRow({ record }: { record: ApiKeyRecord }) {
  const action = useAction<{ secret: string; warning: string }>();
  const [revoking, setRevoking] = useState(false);
  const [rotated, setRotated] = useState<{
    secret: string;
    warning: string;
  } | null>(null);
  const toast = useToast();

  const items = [
    {
      id: "rotate",
      label: "Rotate secret…",
      hint: "Rotating the key immediately invalidates its current secret.",
      disabled: !record.is_active,
      disabledReason: "This key is revoked.",
      run: async () => {
        const result = await action.run(() => api.rotateKey(record.id), {
          success: "Rotated.",
          failure: "Could not rotate this key",
          revalidate: REVALIDATE,
        });
        if (result) setRotated(result);
      },
    },
    {
      id: "copy",
      label: "Copy prefix",
      hint: "Use the prefix to find this key in logs without exposing the secret.",
      run: async () => {
        try {
          await navigator.clipboard.writeText(record.prefix);
          toast.success("Copied.");
        } catch (error) {
          toast.error("Could not copy the key prefix", error);
        }
      },
    },
    {
      id: "revoke",
      label: "Revoke…",
      tone: "danger" as const,
      disabled: !record.is_active,
      disabledReason: "Already revoked.",
      run: () => setRevoking(true),
    },
  ];

  return (
    <li className="flex items-center gap-3 py-2.5">
      <span
        aria-hidden
        className={clsx(
          "h-1.5 w-1.5 shrink-0 rounded-full",
          record.is_active ? "bg-ok" : "bg-ink-faint",
        )}
      />
      <div className="min-w-0 flex-1">
        <p className="truncate text-[13px]">
          {record.name}
          <code className="ms-2 font-mono text-[11.5px] text-ink-faint">
            {record.prefix}…
          </code>
        </p>
        <p className="text-[11.5px] text-ink-faint">
          {record.scopes.includes("*")
            ? "Full workspace access"
            : record.scopes.length
              ? record.scopes.map(permissionName).join(" · ")
              : "No permissions"}{" "}
          ·{" "}
          {record.last_used_at
            ? `last used ${relativeTime(record.last_used_at)}`
            : "never used"}
          {record.revoked_at && ` · revoked ${relativeTime(record.revoked_at)}`}
          {!record.revoked_at &&
            record.expires_at &&
            " · " +
              (record.is_active ? "expires " : "expired ") +
              new Date(record.expires_at).toLocaleString()}
        </p>
      </div>
      <Menu items={items} label={`Actions for ${record.name}`} />

      <ConfirmDialog
        open={revoking}
        onClose={() => setRevoking(false)}
        tone="danger"
        confirmLabel="Revoke key"
        busy={action.busy}
        title={`Revoke ${record.name}?`}
        description="Anything using this key stops working at once."
        consequence="The audit trail keeps a record of this key and its previous activity."
        onConfirm={async () => {
          await action.run(() => api.revokeKey(record.id) as never, {
            success: "Revoked.",
            failure: "Could not revoke this key",
            revalidate: REVALIDATE,
          });
          setRevoking(false);
        }}
      />

      <SecretDialog value={rotated} onClose={() => setRotated(null)} />
    </li>
  );
}

function InviteDialog({
  open,
  onClose,
  grantable,
}: {
  open: boolean;
  onClose: () => void;
  grantable: RoleDescription[];
}) {
  const action = useAction<Member>();
  const [error, setError] = useState<unknown>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState(
    grantable.find((item) => item.value === "viewer")?.value ??
      grantable.at(-1)?.value ??
      "",
  );

  const chosen = grantable.find((entry) => entry.value === role);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title="Add a member"
      description="New members can use Forgot password on the sign-in page to set their first password. Existing members can sign in immediately."
      footer={
        <div className="flex gap-2">
          <Button tone="quiet" onClick={onClose} disabled={action.busy}>
            Cancel
          </Button>
          <Button
            tone="primary"
            disabled={action.busy || !email.trim() || !chosen}
            onClick={async () => {
              setError(null);
              const done = await action.run(
                () => api.addMember({ email: email.trim(), role }),
                {
                  success: `${email} added.`,
                  failure: "Could not add this member",
                  revalidate: REVALIDATE,
                  onError: setError,
                },
              );
              if (done) {
                setEmail("");
                onClose();
              }
            }}
          >
            {action.busy ? "Adding…" : "Add"}
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <FormErrors error={error} />
        <Field label="Email" errors={fieldErrors(error, "email")}>
          {(props) => (
            <TextInput
              {...props}
              type="email"
              value={email}
              autoComplete="email"
              disabled={action.busy}
              placeholder="marker@university.edu"
              onChange={(event) => setEmail(event.target.value)}
            />
          )}
        </Field>
        <Field
          label="Role"
          errors={fieldErrors(error, "role")}
          hint="You can assign roles at your access level or below."
        >
          {(props) => (
            <SelectInput
              {...props}
              value={role}
              disabled={action.busy}
              onChange={(event) => setRole(event.target.value)}
            >
              {grantable.map((entry) => (
                <option key={entry.value} value={entry.value}>
                  {entry.label}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        {chosen && <RolePreview role={chosen} />}
      </div>
    </Dialog>
  );
}

function IssueKeyDialog({
  open,
  onClose,
  grantable,
}: {
  grantable: RoleDescription[];
  open: boolean;
  onClose: () => void;
}) {
  const action = useAction<{ secret: string; warning: string }>();
  const [error, setError] = useState<unknown>(null);
  const [name, setName] = useState("");
  const [unrestricted, setUnrestricted] = useState(false);
  const options = permissionList(grantable);
  const [scopes, setScopes] = useState(
    options.filter((item) => ["run.read", "analytics.read"].includes(item)),
  );
  const [expires, setExpires] = useState("");
  const invalidExpiry = !!expires && !(Date.parse(expires) > Date.now());
  const [issued, setIssued] = useState<{
    secret: string;
    warning: string;
  } | null>(null);

  return (
    <>
      <Dialog
        open={open && !issued}
        onClose={onClose}
        dismissable={!action.busy}
        closeOnBackdrop={false}
        size="lg"
        title="Issue a service-account key"
        description="Choose only the permissions this service needs."
        footer={
          <div className="flex gap-2">
            <Button tone="quiet" onClick={onClose} disabled={action.busy}>
              Cancel
            </Button>
            <Button
              tone="primary"
              disabled={
                action.busy ||
                !name.trim() ||
                invalidExpiry ||
                (!unrestricted && !scopes.length)
              }
              onClick={async () => {
                setError(null);
                const result = await action.run(
                  () =>
                    api.issueKey({
                      name: name.trim(),
                      expires_at: expires
                        ? new Date(expires).toISOString()
                        : null,
                      scopes: unrestricted ? ["*"] : scopes,
                    }),
                  {
                    success: "Key issued.",
                    failure: "Could not issue the service key",
                    revalidate: REVALIDATE,
                    onError: setError,
                  },
                );
                if (result) setIssued(result);
              }}
            >
              {action.busy ? "Issuing…" : "Issue"}
            </Button>
          </div>
        }
      >
        <fieldset disabled={action.busy} className="min-w-0 space-y-4">
          <FormErrors error={error} />
          <Field
            label="Name"
            errors={fieldErrors(error, "name")}
            hint="Name the service or job so you can identify it in the audit log."
          >
            {(props) => (
              <TextInput
                {...props}
                value={name}
                placeholder="CI · nightly cohort export"
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <Field
            label="Expires"
            hint={
              "Optional · " + Intl.DateTimeFormat().resolvedOptions().timeZone
            }
            errors={
              invalidExpiry
                ? ["Choose a future time."]
                : fieldErrors(error, "expires_at")
            }
          >
            {(props) => (
              <TextInput
                {...props}
                type="datetime-local"
                value={expires}
                onChange={(event) => setExpires(event.target.value)}
              />
            )}
          </Field>
          {grantable.some((role) => role.unrestricted) && (
            <Toggle
              label="Unrestricted"
              checked={unrestricted}
              onChange={setUnrestricted}
              hint="Grant all workspace permissions, including member and key management."
            />
          )}
          {!unrestricted && (
            <fieldset className="min-w-0 space-y-2">
              <legend className="text-sm font-semibold">
                Permissions · {scopes.length} selected
              </legend>
              <div className="grid gap-x-4 sm:grid-cols-2">
                {options.map((scope) => (
                  <label
                    key={scope}
                    className="flex min-w-0 cursor-pointer items-center gap-3 rounded-md px-2 py-2 hover:bg-surface-muted has-[:checked]:bg-accent-soft"
                  >
                    <input
                      type="checkbox"
                      className="h-4 w-4 shrink-0 accent-[rgb(var(--accent))]"
                      checked={scopes.includes(scope)}
                      onChange={(event) =>
                        setScopes(
                          event.target.checked
                            ? [...scopes, scope]
                            : scopes.filter((item) => item !== scope),
                        )
                      }
                    />
                    <Permission id={scope} />
                  </label>
                ))}
              </div>
              {!scopes.length && (
                <p className="text-xs text-warn">
                  Select at least one permission.
                </p>
              )}
            </fieldset>
          )}
        </fieldset>
      </Dialog>

      <SecretDialog
        value={issued}
        onClose={() => {
          setIssued(null);
          setName("");
          onClose();
        }}
      />
    </>
  );
}

function SecretDialog({
  value,
  onClose,
}: {
  value: { secret: string; warning: string } | null;
  onClose: () => void;
}) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);

  return (
    <Dialog
      open={Boolean(value)}
      onClose={onClose}
      dismissable={false}
      title="Copy this now"
      description={value?.warning}
      footer={
        <Button tone="primary" onClick={onClose}>
          {copied ? "Done" : "I have copied it"}
        </Button>
      }
    >
      <div className="space-y-3">
        <code className="block break-all rounded-lg border border-line bg-surface-sunken p-3 font-mono text-[12.5px] text-ink">
          {value?.secret}
        </code>
        <Button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(value?.secret ?? "");
              setCopied(true);
              toast.success("Copied.");
            } catch (error) {
              toast.error("Could not copy that", error);
            }
          }}
        >
          Copy to clipboard
        </Button>
        <p className="text-[11.5px] text-ink-faint">
          The server stores only a hash of this. Nothing can show it to you
          again — rotating the key is the only way to get a new one.
        </p>
      </div>
    </Dialog>
  );
}

function describe(error: unknown): string {
  if (error && typeof error === "object" && "message" in error) {
    return String((error as { message: unknown }).message);
  }
  return "That did not work.";
}

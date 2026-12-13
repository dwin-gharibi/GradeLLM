"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";

import { SceneHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import {
  Button,
  Field,
  FormErrors,
  TextInput,
  fieldErrors,
} from "@/components/panels/form";
import { NotificationPreferences } from "@/components/panels/notification-preferences";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import { auth, fetcher, type Me } from "@/lib/api";
import { WorkspacePicker } from "../workspace-picker";

export default function ProfilePage() {
  const { data: me, error } = useSWR<Me>("/me/", fetcher);
  if (error) return <ErrorNote error={error} />;
  if (!me) return <Loading />;

  const service = me.kind === "service_account";
  const permissions = me.permissions ?? me.scopes ?? [];
  const manage =
    permissions.includes("*") || permissions.includes("tenant.manage");

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="profile">
        <Link
          href="/settings"
          className="text-xs font-medium text-accent hover:underline"
        >
          Settings
        </Link>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">
          Your account
        </h1>
        <p className="mt-1 text-[13px] text-ink-muted">
          {service
            ? "Signed in with a service key."
            : "Manage your password, workspace and notifications."}
        </p>
      </SceneHeader>

      <div className="grid min-w-0 items-start gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Card title="Signed in as">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent">
              <Icon name={service ? "access" : "profile"} size={22} />
            </span>
            <div className="min-w-0">
              <p className="text-base font-semibold text-ink">
                {me.name || "Unnamed account"}
              </p>
              <p className="text-xs text-ink-muted">
                {service ? "Service account" : "Personal account"}
              </p>
            </div>
          </div>
          <div className="my-4 space-y-1 border-t border-line pt-4">
            <p className="label">Active workspace</p>
            <WorkspacePicker me={me} />
            {me.tenants.length > 1 && (
              <p className="text-xs leading-relaxed text-ink-muted">
                Switching workspaces affects all open tabs in this browser.
              </p>
            )}
          </div>
          <details className="border-t border-line pt-3 text-[13px]">
            <summary className="cursor-pointer font-medium">
              Your permissions
            </summary>
            {permissions.includes("*") ? (
              <p className="mt-2 text-ink-muted">Full workspace access</p>
            ) : permissions.length ? (
              <ul className="mt-2 grid gap-1.5 font-mono text-xs text-ink-muted sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                {permissions.map((permission) => (
                  <li key={permission}>{permission}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-ink-muted">
                No permissions granted in this workspace.
              </p>
            )}
          </details>
        </Card>

        <div className="min-w-0 space-y-5">
          {service ? (
            <Card
              title="Service key"
              subtitle="This session uses an API key. Passwords and notification preferences are available with a personal account."
            >
              {manage && (
                <Link
                  href="/settings/access"
                  className="text-[13px] font-medium text-accent hover:underline"
                >
                  Manage API keys
                </Link>
              )}
            </Card>
          ) : (
            <ChangePassword />
          )}
          <Card
            title="This browser"
            subtitle="Your appearance settings and sign-in session apply to this device."
          >
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() =>
                  window.dispatchEvent(new Event("gradellm:appearance-open"))
                }
              >
                <Icon name="sliders" size={16} /> Appearance
              </Button>
              <Button
                tone="danger"
                onClick={() => {
                  auth.signOut();
                  window.location.href = "/signin";
                }}
              >
                <Icon name="logout" size={16} /> Sign out of this browser
              </Button>
            </div>
          </Card>
        </div>
      </div>

      {me.active_tenant && <NotificationPreferences readOnly={service} />}
    </div>
  );
}

function ChangePassword() {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const mismatch = confirm.length > 0 && confirm !== next;
  const same = next.length > 0 && next === current;
  const ready =
    current.length > 0 && next.length >= 12 && !same && confirm === next;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      await auth.changePassword(current, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      setVisible(false);
      toast.success("Password changed.");
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Password"
      subtitle="Choose a new password with at least 12 characters."
    >
      <form
        onSubmit={submit}
        className="space-y-4"
        onChange={() => setError(null)}
      >
        <FormErrors error={error} />
        <Field
          label="Current password"
          errors={fieldErrors(error, "current_password")}
        >
          {(props) => (
            <TextInput
              {...props}
              type="password"
              required
              disabled={busy}
              value={current}
              autoComplete="current-password"
              onChange={(event) => setCurrent(event.target.value)}
            />
          )}
        </Field>
        <div className="grid min-w-0 gap-4 sm:grid-cols-2">
          <Field
            label="New password"
            errors={
              same
                ? ["Choose a different password."]
                : fieldErrors(error, "password")
            }
            hint={
              next.length > 0 && next.length < 12
                ? 12 - next.length + " more characters required"
                : undefined
            }
          >
            {(props) => (
              <TextInput
                {...props}
                type={visible ? "text" : "password"}
                value={next}
                required
                disabled={busy}
                autoComplete="new-password"
                minLength={12}
                onChange={(event) => setNext(event.target.value)}
              />
            )}
          </Field>
          <Field
            label="Confirm new password"
            errors={mismatch ? ["Passwords don’t match."] : undefined}
            hint={confirm && !mismatch ? "Passwords match" : undefined}
          >
            {(props) => (
              <TextInput
                {...props}
                type={visible ? "text" : "password"}
                required
                disabled={busy}
                value={confirm}
                autoComplete="new-password"
                onChange={(event) => setConfirm(event.target.value)}
              />
            )}
          </Field>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-[13px]">
            <input
              type="checkbox"
              checked={visible}
              onChange={(event) => setVisible(event.target.checked)}
              className="h-4 w-4 accent-[rgb(var(--accent))]"
            />
            Show new password
          </label>
          <Button tone="primary" type="submit" disabled={busy || !ready}>
            {busy ? "Changing…" : "Change password"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

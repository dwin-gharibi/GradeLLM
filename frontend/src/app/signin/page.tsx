"use client";

import { Icon } from "@/components/icon";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import clsx from "clsx";

import Link from "next/link";

import {
  Alert,
  AuthLayout,
  CONTROL,
  Labelled,
  Submit,
} from "@/components/auth-layout";
import { ApiError, auth, type Me } from "@/lib/api";
import type { AuthOptions } from "@/lib/auth-options";
import { safeInternalPath } from "@/lib/navigation";

import { AuthAccess } from "./auth-access";

function SignInForm({ options }: { options: AuthOptions }) {
  const params = useSearchParams();
  const next = safeInternalPath(params.get("next"));

  const hasTabs = options.password_login && options.key_login;
  const [mode, setMode] = useState<"password" | "key">(
    options.password_login ? "password" : "key",
  );
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [reveal, setReveal] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me: Me =
        mode === "password"
          ? await auth.signIn(username, password)
          : await auth.useApiKey(key);
      if (!me.active_tenant && me.tenants.length > 1) {
        window.location.replace(
          `/signin/tenant?next=${encodeURIComponent(next)}`,
        );
        return;
      }
      window.location.replace(next);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "We couldn’t reach GradeLLM. Check your connection and try again.",
      );
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Sign in"
      description={
        hasTabs
          ? "Use your username and password or a workspace API key."
          : options.password_login
            ? "Enter your username and password."
            : "Use a workspace API key to sign in."
      }
      footer={
        options.registration && (
          <p>
            New here?{" "}
            <Link
              href="/signin/new"
              className="text-accent underline underline-offset-2"
            >
              Create a workspace
            </Link>
            .
          </p>
        )
      }
    >
      {hasTabs && (
        <div
          className="mt-6 flex rounded-lg border border-line bg-surface-sunken p-0.5"
          role="tablist"
          aria-label="Sign-in method"
        >
          {(["password", "key"] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={mode === value}
              aria-controls="signin-panel"
              id={`signin-tab-${value}`}
              tabIndex={mode === value ? 0 : -1}
              onKeyDown={(event) => {
                if (
                  !["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                    event.key,
                  )
                )
                  return;
                event.preventDefault();
                const next =
                  event.key === "Home"
                    ? "password"
                    : event.key === "End"
                      ? "key"
                      : mode === "password"
                        ? "key"
                        : "password";
                setReveal(false);
                setMode(next);
                setError(null);
                document.getElementById(`signin-tab-${next}`)?.focus();
              }}
              onClick={() => {
                setReveal(false);
                setMode(value);
                setError(null);
              }}
              className={clsx(
                "flex flex-1 items-center justify-center gap-2 rounded-[7px] px-3 py-2 text-[13px] font-medium transition-all duration-150",
                mode === value
                  ? "bg-surface text-ink shadow-elevate"
                  : "text-ink-muted hover:text-ink",
              )}
            >
              {value === "password" ? "Password" : "API key"}
            </button>
          ))}
        </div>
      )}

      <form
        id="signin-panel"
        role={hasTabs ? "tabpanel" : undefined}
        aria-labelledby={hasTabs ? `signin-tab-${mode}` : undefined}
        onSubmit={submit}
        className="mt-5 space-y-3.5"
      >
        {mode === "password" ? (
          <>
            <Labelled label="Username">
              {(id) => (
                <input
                  id={id}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  required
                  className={CONTROL}
                />
              )}
            </Labelled>
            <Labelled label="Password">
              {(id) => (
                <div className="relative">
                  <input
                    id={id}
                    type={reveal ? "text" : "password"}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    autoComplete="current-password"
                    required
                    className={CONTROL + " pe-12"}
                  />
                  <button
                    type="button"
                    className="tool-icon absolute end-1 top-2.5"
                    aria-label={reveal ? "Hide password" : "Show password"}
                    onClick={() => setReveal(!reveal)}
                  >
                    <Icon name={reveal ? "eye-off" : "eye"} />
                  </button>
                </div>
              )}
            </Labelled>
            {options.password_reset && (
              <p className="text-end">
                <Link
                  href="/signin/forgot"
                  className="text-[12px] text-ink-muted hover:text-accent underline underline-offset-2"
                >
                  Forgotten your password?
                </Link>
              </p>
            )}
          </>
        ) : (
          <Labelled
            label="Service-account key"
            hint="Paste a service key from Members & API keys in your workspace settings."
          >
            {(id) => (
              <input
                id={id}
                value={key}
                type="password"
                autoComplete="off"
                onChange={(event) => setKey(event.target.value)}
                placeholder="glm_…"
                required
                spellCheck={false}
                className={clsx(CONTROL, "font-mono")}
              />
            )}
          </Labelled>
        )}

        {error && <Alert>{error}</Alert>}

        <Submit busy={busy}>{busy ? "Signing in…" : "Sign in"}</Submit>
      </form>
    </AuthLayout>
  );
}

export default function SignInPage() {
  return (
    <Suspense fallback={null}>
      <AuthAccess flow="signin">
        {(options) => (
          <SignInForm
            key={`${options.password_login}-${options.key_login}`}
            options={options}
          />
        )}
      </AuthAccess>
    </Suspense>
  );
}

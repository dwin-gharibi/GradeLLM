"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Alert,
  AuthLayout,
  CONTROL,
  Labelled,
  Submit,
} from "@/components/auth-layout";
import { ApiError, auth } from "@/lib/api";

import { AuthAccess } from "../auth-access";

function ResetForm() {
  const router = useRouter();
  const params = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";

  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [messages, setMessages] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const mismatch = confirm.length > 0 && confirm !== password;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessages([]);
    try {
      await auth.confirmPasswordReset({ uid, token, password });
      router.push("/");
    } catch (caught) {
      if (caught instanceof ApiError && caught.detail) {
        const detail = caught.detail as Record<string, unknown>;
        const collected = Object.values(detail)
          .flatMap((value) => (Array.isArray(value) ? value : [value]))
          .map(String);
        setMessages(collected);
        if (collected.length === 0) setError(caught.message);
      } else {
        setError(
          "We couldn’t reach GradeLLM. Check your connection and try again.",
        );
      }
      setBusy(false);
    }
  }

  if (!uid || !token) {
    return (
      <AuthLayout
        title="That link is incomplete"
        description="Open the full link from your email or request a new one."
        footer={
          <p>
            <Link
              href="/signin/forgot"
              className="text-accent underline underline-offset-2"
            >
              Ask for a new link
            </Link>
          </p>
        }
      >
        <p className="mt-6 text-[13px] leading-relaxed text-ink-muted">
          Some mail clients wrap long links across lines. Copying the whole
          address from the message usually fixes it.
        </p>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Choose a new password"
      description="After you change your password, all previous reset links will expire."
      footer={
        <p>
          <Link
            href="/signin"
            className="text-accent underline underline-offset-2"
          >
            Back to sign in
          </Link>
        </p>
      }
    >
      <form onSubmit={submit} className="mt-6 space-y-3.5">
        <Labelled
          label="New password"
          hint="At least twelve characters, and checked against the deployment's own rules."
        >
          {(id) => (
            <input
              id={id}
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
              minLength={12}
              autoFocus
              required
              className={CONTROL}
            />
          )}
        </Labelled>

        <Labelled label="Repeat it">
          {(id) => (
            <input
              id={id}
              type="password"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
              autoComplete="new-password"
              required
              aria-invalid={mismatch || undefined}
              className={CONTROL}
            />
          )}
        </Labelled>
        {mismatch && (
          <p role="alert" className="-mt-1.5 text-[11.5px] text-bad">
            Those do not match.
          </p>
        )}

        {messages.length > 0 && <Alert>{messages.join(" ")}</Alert>}
        {error && <Alert>{error}</Alert>}

        <Submit busy={busy} disabled={mismatch || password.length < 12}>
          {busy ? "Setting…" : "Set password and sign in"}
        </Submit>
      </form>
    </AuthLayout>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={null}>
      <AuthAccess flow="password_reset">{() => <ResetForm />}</AuthAccess>
    </Suspense>
  );
}

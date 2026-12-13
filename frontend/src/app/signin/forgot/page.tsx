"use client";

import Link from "next/link";
import { useState } from "react";

import {
  Alert,
  AuthLayout,
  CONTROL,
  Labelled,
  Notice,
  Submit,
} from "@/components/auth-layout";
import { auth } from "@/lib/api";

import { AuthAccess } from "../auth-access";

export default function ForgotPasswordPage() {
  return (
    <AuthAccess flow="password_reset">
      {() => <ForgotPasswordForm />}
    </AuthAccess>
  );
}

function ForgotPasswordForm() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.requestPasswordReset(email);
      setSent(true);
    } catch {
      setError(
        "We couldn’t reach GradeLLM. Check your connection and try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Reset your password"
      description="Enter the email address you use for GradeLLM."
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
      {sent ? (
        <div className="mt-6 space-y-3">
          <Notice>
            If an account exists for {email}, a reset link is on its way. You
            can use it once.
          </Notice>
          <p className="text-[11.5px] leading-relaxed text-ink-faint">
            If the email doesn’t arrive, check your spam folder or try another
            address.
          </p>
          <button
            type="button"
            onClick={() => setSent(false)}
            className="text-[12px] text-ink-muted hover:text-accent underline underline-offset-2"
          >
            Use a different address
          </button>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-3.5">
          <Labelled label="Email">
            {(id) => (
              <input
                id={id}
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                autoFocus
                required
                className={CONTROL}
              />
            )}
          </Labelled>

          {error && <Alert>{error}</Alert>}

          <Submit busy={busy} disabled={!email.trim()}>
            {busy ? "Sending…" : "Send reset link"}
          </Submit>
        </form>
      )}
    </AuthLayout>
  );
}

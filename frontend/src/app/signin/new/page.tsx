"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  Alert,
  AuthLayout,
  CONTROL,
  Labelled,
  Submit,
} from "@/components/auth-layout";
import { ApiError, auth } from "@/lib/api";

import { AuthAccess } from "../auth-access";

function slugify(value: string) {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 56);
}

export default function SignUpPage() {
  return <AuthAccess flow="registration">{() => <SignUpForm />}</AuthAccess>;
}

function SignUpForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organisation, setOrganisation] = useState("");
  const [slug, setSlug] = useState("");
  const [fields, setFields] = useState<Record<string, string[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const derived = slug || slugify(organisation);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setFields({});
    try {
      await auth.signUp({
        email,
        password,
        organisation,
        ...(slug ? { slug } : {}),
      });
      router.push("/");
    } catch (caught) {
      if (caught instanceof ApiError && caught.detail) {
        const detail = caught.detail as Record<string, unknown>;
        const collected: Record<string, string[]> = {};
        for (const [key, value] of Object.entries(detail)) {
          if (Array.isArray(value)) collected[key] = value.map(String);
        }
        setFields(collected);
        if (Object.keys(collected).length === 0) setError(caught.message);
      } else {
        setError(
          "We couldn’t reach GradeLLM. Check your connection and try again.",
        );
      }
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Create a workspace"
      description="You’ll own this workspace and can invite your teaching team."
      footer={
        <p>
          Already have an account?{" "}
          <Link
            href="/signin"
            className="text-accent underline underline-offset-2"
          >
            Sign in
          </Link>
          .
        </p>
      }
    >
      <form onSubmit={submit} className="mt-6 space-y-3.5">
        <Labelled
          label="Organisation"
          hint={
            derived ? (
              <>
                Its address will be{" "}
                <code className="font-mono text-ink-muted">{derived}</code>.
              </>
            ) : (
              "The department, course or institution this workspace is for."
            )
          }
        >
          {(id) => (
            <input
              id={id}
              value={organisation}
              onChange={(event) => setOrganisation(event.target.value)}
              placeholder="Department of Computer Science"
              autoFocus
              required
              className={CONTROL}
            />
          )}
        </Labelled>
        <FieldErrors messages={fields.organisation ?? fields.slug} />

        <Labelled
          label="Address"
          hint="Optional. Lower case, hyphenated. Taken names get the next free variant."
        >
          {(id) => (
            <input
              id={id}
              value={slug}
              onChange={(event) => setSlug(slugify(event.target.value))}
              placeholder={slugify(organisation) || "cs-dept"}
              spellCheck={false}
              className={`${CONTROL} font-mono`}
            />
          )}
        </Labelled>

        <Labelled label="Email">
          {(id) => (
            <input
              id={id}
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              required
              className={CONTROL}
            />
          )}
        </Labelled>
        <FieldErrors messages={fields.email} />

        <Labelled
          label="Password"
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
              required
              className={CONTROL}
            />
          )}
        </Labelled>
        <FieldErrors messages={fields.password} />

        {error && <Alert>{error}</Alert>}

        <Submit busy={busy} disabled={!organisation.trim() || !email.trim()}>
          {busy ? "Creating…" : "Create workspace"}
        </Submit>
      </form>
    </AuthLayout>
  );
}

function FieldErrors({ messages }: { messages?: string[] }) {
  if (!messages?.length) return null;
  return (
    <p role="alert" className="-mt-1.5 text-[11.5px] leading-relaxed text-bad">
      {messages.join(" ")}
    </p>
  );
}

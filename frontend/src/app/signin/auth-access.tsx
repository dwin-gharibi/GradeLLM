"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { AuthLayout } from "@/components/auth-layout";
import { session } from "@/lib/api";
import { useAuthOptions, type AuthOptions } from "@/lib/auth-options";

type Flow = "signin" | "registration" | "password_reset";

const unavailable = {
  signin: {
    title: "Sign-in is paused",
    description:
      "Contact your administrator if you need access to this workspace.",
  },
  registration: {
    title: "Registration is closed",
    description: "Ask your administrator to add you to a workspace.",
  },
  password_reset: {
    title: "Password resets are disabled",
    description:
      "Contact your administrator for help recovering access to your account.",
  },
};

export function AuthAccess({
  flow,
  children,
}: {
  flow: Flow;
  children: (options: AuthOptions) => ReactNode;
}) {
  const { data, error, retry } = useAuthOptions();
  if (!data && !error) {
    return (
      <AuthLayout title="Checking access">
        <p role="status" className="mt-2 text-sm text-ink-muted">
          Loading sign-in options…
        </p>
      </AuthLayout>
    );
  }

  const canSignIn = data && (data.password_login || data.key_login);
  const available = flow === "signin" ? canSignIn : data?.[flow];
  if (data && !error && available) return children(data);

  const signedIn = session.isSignedIn();
  const showSignIn = canSignIn && flow !== "signin" && !error;
  return (
    <AuthLayout
      title={error ? "Can’t load sign-in options" : unavailable[flow].title}
      description={
        error ? (
          <span role="alert">Check your connection and try again.</span>
        ) : (
          unavailable[flow].description
        )
      }
    >
      <div className="mt-6 flex flex-wrap items-center gap-4 text-[13px]">
        {showSignIn ? (
          <Link
            className="text-accent underline underline-offset-2"
            href="/signin"
          >
            Back to sign in
          </Link>
        ) : (
          <button
            type="button"
            onClick={retry}
            className="rounded-lg bg-accent px-4 py-2.5 font-medium text-white"
          >
            {error ? "Try again" : "Check again"}
          </button>
        )}
        <Link className="text-ink-muted underline underline-offset-2" href="/">
          {signedIn ? "Open workspace" : "Back to home"}
        </Link>
      </div>
    </AuthLayout>
  );
}

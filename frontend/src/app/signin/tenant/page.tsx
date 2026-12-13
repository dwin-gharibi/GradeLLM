"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import clsx from "clsx";

import { Alert, AuthLayout } from "@/components/auth-layout";
import { auth, session, type Me } from "@/lib/api";
import { safeInternalPath } from "@/lib/navigation";

function TenantPicker() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeInternalPath(params.get("next"));

  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!session.isSignedIn()) {
      router.replace(`/signin?next=${encodeURIComponent(next)}`);
      return;
    }
    auth
      .adopt()
      .then((found) => {
        if (found.tenants.length === 1) {
          session.setTenant(found.tenants[0].slug);
          router.replace(next);
          return;
        }
        setMe(found);
      })
      .catch(() =>
        setError(
          "We couldn’t reach GradeLLM. Check your connection and try again.",
        ),
      );
  }, [next, router]);

  function choose(slug: string) {
    session.setTenant(slug);
    router.replace(next);
  }

  return (
    <AuthLayout
      title="Choose an organisation"
      description="Select a workspace to open its assignments, submissions and grades."
    >
      {error ? <Alert>{error}</Alert> : null}
      {me === null && !error ? (
        <p className="text-sm text-ink-faint">Loading your organisations…</p>
      ) : null}
      <ul className="flex flex-col gap-2">
        {(me?.tenants ?? []).map((option) => (
          <li key={option.slug}>
            <button
              type="button"
              onClick={() => choose(option.slug)}
              className={clsx(
                "flex w-full items-center justify-between rounded-lg border",
                "border-line bg-surface px-4 py-3 text-left transition-colors",
                "hover:border-accent hover:bg-surface-muted",
              )}
            >
              <span>
                <span className="block text-sm text-ink">{option.name}</span>
                <span className="block text-[11px] text-ink-faint">
                  {option.slug}
                </span>
              </span>
              <span className="text-[11px] uppercase tracking-wide text-ink-faint">
                {option.role}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </AuthLayout>
  );
}

export default function ChooseTenantPage() {
  return (
    <Suspense fallback={null}>
      <TenantPicker />
    </Suspense>
  );
}

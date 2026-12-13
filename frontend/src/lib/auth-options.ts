"use client";

import useSWR from "swr";
import { SITE_ONLY } from "@/lib/site-mode";

export interface AuthOptions {
  registration: boolean;
  password_login: boolean;
  password_reset: boolean;
  key_login: boolean;
}

const optionsUrl = `${process.env.NEXT_PUBLIC_AUTH_BASE ?? "/api/auth"}/options/`;

async function readOptions(url: string): Promise<AuthOptions> {
  const response = await fetch(url, {
    cache: "no-store",
    credentials: "omit",
    referrerPolicy: "no-referrer",
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(12_000),
  });
  if (!response.ok) throw new Error("Sign-in options are unavailable.");
  const options = await response.json();
  if (
    typeof options?.registration !== "boolean" ||
    typeof options?.password_login !== "boolean" ||
    typeof options?.password_reset !== "boolean" ||
    typeof options?.key_login !== "boolean"
  ) {
    throw new Error("Incomplete sign-in options.");
  }
  return options;
}

export function useAuthOptions() {
  const { data, error, mutate } = useSWR<AuthOptions, unknown>(
    SITE_ONLY ? null : optionsUrl,
    readOptions,
    { revalidateOnFocus: true, shouldRetryOnError: false },
  );
  return {
    data,
    error,
    retry: () => {
      void mutate();
    },
  };
}

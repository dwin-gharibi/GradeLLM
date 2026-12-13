"use client";

import useSWR from "swr";
import { ErrorNote } from "@/components/primitives";
import { Notice, RetryAction } from "@/components/notice";
import { ApiError, fetcher } from "@/lib/api";

function temporary(error: unknown) {
  if (!(error instanceof ApiError)) return true;
  return error.status >= 500 || error.status === 408 || error.status === 429;
}

export function useSnapshot<T>(
  tenant: string,
  path: string | null,
  seconds: number,
  load?: () => Promise<T>,
  revision = "",
) {
  const query = useSWR(
    path
      ? path + "#queue:" + encodeURIComponent(tenant) + ":" + revision
      : null,
    async () => {
      const value = load ? await load() : await fetcher<T>(path!);
      return { value, at: new Date().toLocaleTimeString() };
    },
    {
      refreshInterval: seconds * 1000,
      revalidateOnFocus: seconds > 0,
      revalidateOnReconnect: seconds > 0,
      shouldRetryOnError: (error) => seconds > 0 && temporary(error),
      errorRetryInterval: Math.max(10, seconds) * 1000,
    },
  );
  const snapshot =
    query.error && !temporary(query.error) ? undefined : query.data;
  return {
    data: snapshot?.value,
    at: snapshot?.at,
    error: query.error as unknown,
    busy: query.isValidating,
    retry: () => {
      if (path && !query.isValidating) void query.mutate();
    },
  };
}

export type Snapshot<T> = ReturnType<typeof useSnapshot<T>>;

export function RequestIssue({
  snapshot,
  name,
}: {
  snapshot: Snapshot<unknown>;
  name: string;
}) {
  if (!snapshot.error) return null;
  if (!snapshot.data) {
    return (
      <ErrorNote
        title={"Couldn’t load " + name}
        error={snapshot.error}
        onRetry={snapshot.retry}
        retrying={snapshot.busy}
      />
    );
  }
  return (
    <Notice
      tone="warning"
      title={"Couldn’t refresh " + name}
      action={<RetryAction onRetry={snapshot.retry} busy={snapshot.busy} />}
    >
      Showing the last successful update at {snapshot.at}. The current state is
      unknown.
    </Notice>
  );
}

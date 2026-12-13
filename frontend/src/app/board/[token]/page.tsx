"use client";

import { SceneHeader } from "@/components/extension-header";
import { use } from "react";
import useSWR from "swr";

import { BoardMeta, StandingsTable } from "@/components/panels/standings";
import { shared, type Standings } from "@/lib/api";
import { Loading } from "@/components/primitives";
import { Button } from "@/components/panels/form";
import { Icon } from "@/components/icon";

export default function PublicBoard({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = use(params);
  const { data, error, isLoading, isValidating, mutate } = useSWR<Standings>(
    `share:${token}`,
    () => shared.standings(token),
    {
      refreshInterval: (latest) =>
        latest ? Math.max(5, latest.board.refresh_seconds) * 1000 : 15_000,
      revalidateOnFocus: true,
    },
  );

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-4 py-10">
      {isLoading && <Loading label="Loading the board" />}

      {error != null && (
        <SceneHeader scene="access">
          <h1 className="text-lg font-semibold">This board is not available</h1>
          <p className="mt-2 text-sm text-ink-muted">
            {(error as { message?: string }).message ??
              "The link may have been rotated, or the board may not be open yet."}
          </p>
          <Button
            className="mt-3"
            disabled={isValidating}
            onClick={() => void mutate()}
          >
            Try again
          </Button>
        </SceneHeader>
      )}

      {data && !error && (
        <>
          <SceneHeader scene="results" className="space-y-2">
            <h1 className="text-2xl font-semibold">{data.board.title}</h1>
            {data.board.description && (
              <p className="text-sm text-ink-muted">{data.board.description}</p>
            )}
            <BoardMeta data={data} />
          </SceneHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold tracking-tight">Standings</h2>
            <Button disabled={isValidating} onClick={() => void mutate()}>
              <Icon name="history" size={15} />{" "}
              {isValidating ? "Refreshing…" : "Refresh"}
            </Button>
          </div>
          <StandingsTable data={data} />
          <p className="text-xs text-ink-muted">
            Updated {new Date(data.generated_at).toLocaleString()}
          </p>
        </>
      )}
    </main>
  );
}

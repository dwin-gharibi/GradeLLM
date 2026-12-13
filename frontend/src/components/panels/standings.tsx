"use client";

import clsx from "clsx";
import { useState } from "react";
import { TextInput } from "./form";
import { Icon } from "@/components/icon";

import type { Standings } from "@/lib/api";

function medal(position: number): string {
  if (position === 1) return "text-warn";
  if (position === 2) return "text-ink";
  if (position === 3) return "text-warn";
  return "text-ink-faint";
}

export function StandingsTable({
  data,
  dense = false,
}: {
  data: Standings;
  dense?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [percent, setPercent] = useState(false);
  const rows = data.rows.filter(
    (row) =>
      row.label.toLowerCase().includes(search.trim().toLowerCase()) ||
      String(row.position) === search.trim(),
  );
  if (!data.rows.length) {
    return (
      <p className="rounded border border-line-strong p-6 text-center text-sm text-ink-muted">
        Nobody is on the board yet.
      </p>
    );
  }

  return (
    <div className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 p-3">
        <div className="relative min-w-0 flex-1">
          <Icon
            name="search"
            size={15}
            className="absolute start-3 top-2.5 text-ink-muted"
          />
          <TextInput
            type="search"
            placeholder="Find entrant or rank"
            className="max-w-xs ps-9"
            aria-label="Find entrant or rank"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <button
          type="button"
          aria-pressed={percent}
          className="rounded-lg border border-line px-3 py-2 text-xs hover:bg-surface-muted"
          onClick={() => setPercent(!percent)}
        >
          {percent ? "Show points" : "Show %"}
        </button>
      </div>
      <div className="overflow-x-auto">
        <table
          className="w-full border-collapse text-sm"
          aria-label="Entrant rankings"
        >
          <thead>
            <tr className="border-b border-line-strong text-left text-xs uppercase tracking-wide text-ink-faint">
              <th className="px-3 py-2 font-medium">Rank</th>
              <th className="py-2 pr-3 font-medium">Entrant</th>
              <th className="py-2 pr-3 text-right font-medium">Score</th>
              {!dense && (
                <th className="py-2 pr-3 text-right font-medium">Attempts</th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr
                key={`${row.position}-${row.label}-${index}`}
                className={clsx(
                  "border-t border-line hover:bg-surface-muted",
                  row.is_you && "bg-accent-soft",
                )}
              >
                <td
                  className={clsx(
                    "px-3 py-3 font-semibold tabular-nums",
                    medal(row.position),
                  )}
                >
                  {row.position}
                </td>
                <td className="py-2 pr-3 [overflow-wrap:anywhere]">
                  {row.label}
                  {row.is_you && (
                    <span className="ml-2 rounded bg-accent px-1.5 py-0.5 text-[10px] font-medium text-white">
                      you
                    </span>
                  )}
                </td>
                <td className="py-2 pr-3 text-right font-mono tabular-nums">
                  {percent ? (
                    row.percentage.toFixed(1) + "%"
                  ) : (
                    <>
                      {row.points.toFixed(1)}
                      <span className="text-ink-faint">
                        /{row.max_points.toFixed(0)}
                      </span>
                    </>
                  )}
                  <span
                    className="ms-auto mt-1 block h-1 w-16 rounded-full bg-surface-sunken"
                    aria-hidden
                  >
                    <span
                      className="block h-full rounded-full bg-accent"
                      style={{
                        width: Math.max(0, Math.min(100, row.percentage)) + "%",
                      }}
                    />
                  </span>
                </td>
                {!dense && (
                  <td className="py-2 pr-3 text-right tabular-nums text-ink-faint">
                    {row.attempts}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && (
        <p role="status" className="p-4 text-sm text-ink-muted">
          No matching ranks or entrants.
        </p>
      )}
    </div>
  );
}

export function BoardMeta({ data }: { data: Standings }) {
  return (
    <p className="text-xs text-ink-faint">
      {data.entrants} entrant{data.entrants === 1 ? "" : "s"} ·{" "}
      {data.board.ranking.replaceAll("_", " ")}
      {data.frozen ? (
        <>
          {" · "}
          <span className="text-warn">
            frozen
            {data.board.frozen_at
              ? ` since ${new Date(data.board.frozen_at).toLocaleString()}`
              : ""}
          </span>
        </>
      ) : (
        <>
          {" · "}updating every {data.board.refresh_seconds}s
        </>
      )}
    </p>
  );
}

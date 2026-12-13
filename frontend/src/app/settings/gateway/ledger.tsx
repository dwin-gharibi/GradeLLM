"use client";

import { useState } from "react";
import useSWR from "swr";
import {
  ChevronLeft,
  ChevronRight,
  X,
  ListFilter,
  ReceiptText,
} from "lucide-react";
import clsx from "clsx";
import { gateway } from "@/lib/gateway";
import { Button, SelectInput } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";

export type LedgerFilter = { label: string; params: Record<string, string> };

export function money(raw?: string | null) {
  if (raw == null || !Number.isFinite(Number(raw))) return "—";
  const value = Number(raw);
  if (value > 0 && value < 0.000001) return "<$0.000001";
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: value < 1 ? 6 : 4,
  });
}

const outcomes: Record<string, string> = {
  ok: "Completed",
  error: "Error",
  unavailable: "Unavailable",
  refused: "Refused",
};
const size = 15;

export function Ledger({
  filter,
  clear,
}: {
  filter?: LedgerFilter;
  clear: () => void;
}) {
  const [outcome, setOutcome] = useState("");
  const [page, setPage] = useState(1);
  const params = {
    ...filter?.params,
    ...(outcome ? { outcome } : {}),
    page_size: String(size),
    page: String(page),
  };
  const rows = useSWR("/spend/ledger/?" + new URLSearchParams(params), () =>
    gateway.ledger(params),
  );
  const count = rows.data?.count;
  const changePage = (next: number) => {
    setPage(next);
    document
      .getElementById("call-history")
      ?.scrollIntoView({ block: "nearest" });
  };
  return (
    <section>
      <div
        id="call-history"
        className="mb-4 flex scroll-mt-16 flex-wrap items-center justify-between gap-3"
      >
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Call history</h2>
          <p className="mt-1 text-[13px] text-ink-muted">
            {count != null &&
              count.toLocaleString() + (count === 1 ? " call · " : " calls · ")}
            {filter?.params.since ? "Selected period" : "All dates"} · Local
            time
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {filter && (
            <button
              type="button"
              onClick={() => {
                setPage(1);
                clear();
              }}
              className="inline-flex items-center gap-2 rounded-md bg-accent-soft px-3 py-2 text-[13px] font-medium text-accent"
            >
              <ListFilter size={14} aria-hidden />
              {filter.label}
              <X size={14} aria-hidden />
              <span className="sr-only">Clear filter</span>
            </button>
          )}
          <div>
            <SelectInput
              aria-label="Filter ledger by outcome"
              value={outcome}
              onChange={(e) => {
                setPage(1);
                setOutcome(e.target.value);
              }}
            >
              <option value="">All outcomes</option>
              {Object.entries(outcomes).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </SelectInput>
          </div>
        </div>
      </div>
      {rows.error ? (
        <ErrorNote error={rows.error} />
      ) : !rows.data ? (
        <Loading />
      ) : !rows.data.results.length ? (
        <div className="flex flex-col items-center gap-3 border-y border-line py-12 text-sm text-ink-muted">
          <ReceiptText size={23} aria-hidden />
          {outcome || filter
            ? "No model calls match these filters."
            : "No model calls recorded yet."}
        </div>
      ) : (
        <table
          aria-label="Model calls"
          className="block w-full text-start text-[13px] md:table"
        >
          <thead className="sr-only md:not-sr-only md:table-header-group">
            <tr className="text-xs font-medium text-ink-muted">
              {[
                "Time",
                "Model / Judge",
                "Service key",
                "Tokens",
                "Latency",
                "Cost",
                "Outcome",
              ].map((text, i) => (
                <th
                  key={text}
                  scope="col"
                  className={clsx(
                    "py-2 pe-3 text-start font-medium",
                    i >= 3 && i <= 5 && "!text-end",
                  )}
                >
                  {text}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="block divide-y divide-line border-y border-line md:table-row-group">
            {rows.data.results.map((row) => (
              <tr
                key={row.id}
                className="grid grid-cols-2 items-baseline gap-y-2 py-4 tabular-nums hover:bg-surface-muted md:table-row [&>td]:pe-3 md:[&>td]:py-3"
              >
                <td className="text-xs text-ink-muted">
                  <time
                    dateTime={row.created_at}
                    className="whitespace-nowrap"
                    title={new Date(row.created_at).toLocaleString()}
                  >
                    {new Date(row.created_at).toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </time>
                </td>
                <td className="col-span-2 row-start-1">
                  <p className="font-medium">
                    {row.model || row.model_group || "Unassigned"}
                  </p>
                  <p className="mt-0.5 text-xs text-ink-muted">{row.judge}</p>
                </td>
                <td className="text-ink-muted">
                  {row.key_name === "unattributed"
                    ? "Unassigned"
                    : (row.key_name ?? "—")}
                </td>
                <td
                  className="text-ink-muted md:text-end"
                  title={
                    row.prompt_tokens +
                    " input · " +
                    row.completion_tokens +
                    " output"
                  }
                >
                  {(row.prompt_tokens + row.completion_tokens).toLocaleString()}
                  <span className="md:hidden"> tokens</span>
                </td>
                <td className="text-ink-muted md:text-end">
                  {row.latency_ms < 1000
                    ? row.latency_ms + " ms"
                    : (row.latency_ms / 1000).toFixed(2) + " s"}
                </td>
                <td className="font-medium md:text-end">
                  {money(row.cost_usd)}
                </td>
                <td
                  className={clsx(
                    "text-xs font-medium",
                    row.outcome === "ok"
                      ? "text-ok"
                      : row.outcome === "error"
                        ? "text-bad"
                        : "text-warn",
                  )}
                >
                  {outcomes[row.outcome] ?? row.outcome}
                  {row.refusal_code &&
                    " · " + row.refusal_code.replaceAll("_", " ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(page > 1 || (count ?? 0) > size) && (
        <footer className="mt-4 flex items-center justify-end gap-3">
          <Button disabled={page === 1} onClick={() => changePage(page - 1)}>
            <ChevronLeft size={15} aria-hidden /> Previous
          </Button>
          <span className="text-xs tabular-nums text-ink-muted">
            Page {page}
            {count != null && " of " + Math.ceil(count / size)}
          </span>
          <Button
            disabled={!count || page * size >= count}
            onClick={() => changePage(page + 1)}
          >
            Next <ChevronRight size={15} aria-hidden />
          </Button>
        </footer>
      )}
    </section>
  );
}

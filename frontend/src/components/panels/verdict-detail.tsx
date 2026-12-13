import type { RunEvidence } from "@/lib/test-results";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 6,
});

function Usage({ row }: { row: RunEvidence }) {
  if (row.cache_hit) {
    const original =
      row.artifacts && "cached_produced_at" in row.artifacts
        ? row.artifacts.cached_produced_at
        : null;
    return (
      <span>
        Cached verdict
        {typeof original === "string" &&
          Number.isFinite(Date.parse(original)) && (
            <>
              {" "}
              from{" "}
              <time dateTime={original}>
                {new Date(original).toLocaleString()}
              </time>
            </>
          )}
      </span>
    );
  }

  const cost = Number(row.cost_usd);
  return (
    <>
      <span>
        {row.tokens_used > 0
          ? `${row.tokens_used.toLocaleString()} ${row.tokens_used === 1 ? "token" : "tokens"}`
          : "Token count not recorded"}
      </span>
      <span>
        {Number.isFinite(cost) && cost > 0
          ? `Recorded cost ${dollars.format(cost)}`
          : "No cost recorded"}
      </span>
    </>
  );
}

export function VerdictDetail({ row }: { row: RunEvidence }) {
  const { value, confidence, summary } = row;
  const model = row.judge || value.judge;
  const offline = model === "heuristic-v1" || model === "heuristic";
  return (
    <article className="min-w-0 space-y-2 py-3 [overflow-wrap:anywhere]">
      <header className="flex flex-wrap items-baseline justify-between gap-2 text-sm font-semibold">
        <span>{model || "Model not recorded"}</span>
        {typeof value.score === "number" &&
          typeof value.max_score === "number" && (
            <span className="tabular-nums">
              {+value.score.toFixed(4)} / {+value.max_score.toFixed(4)} pts
            </span>
          )}
      </header>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs tabular-nums text-ink-muted">
        {offline && (
          <span className="font-medium text-warn">
            Offline preview using local rules
          </span>
        )}
        {Number.isFinite(confidence) && (
          <span>{Math.round(confidence * 100)}% confidence</span>
        )}
        {(!offline || row.cache_hit) && <Usage row={row} />}
      </div>
      <p className="whitespace-pre-wrap text-sm leading-relaxed">
        {value.reasoning?.trim() ||
          summary?.trim() ||
          "No reasoning was recorded."}
      </p>
    </article>
  );
}

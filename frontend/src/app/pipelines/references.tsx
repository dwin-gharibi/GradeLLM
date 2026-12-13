import { useState } from "react";
import { Button, TextInput } from "@/components/panels/form";
import {
  evaluateReferences,
  percent,
  readReferences,
  references,
  type Marks,
} from "@/lib/reference-scores";
import type { Comparison } from "./comparison";

function download(name: string, data: unknown) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function signed(value: number | null) {
  return value === null ? "—" : (value > 0 ? "+" : "") + value.toFixed(2);
}

export function ReferenceScores({
  data,
  pipeline,
}: {
  data: Comparison;
  pipeline: string;
}) {
  const [marks, setMarks] = useState<Marks>({});
  const [range, setRange] = useState("5");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const tolerance = percent(range);
  const currentMarks = Object.fromEntries(
    data.pairs.map(({ submission }) => [submission, marks[submission] ?? ""]),
  );
  const invalid = Object.values(currentMarks).some(
    (value) => value.trim() && percent(value) === null,
  );
  const scores = evaluateReferences(data.pairs, currentMarks, tolerance ?? 0);
  const disabled = loading || invalid || tolerance === null || !scores.marked;
  async function load(file: File) {
    setLoading(true);
    setError("");
    try {
      if (file.size > 65536)
        throw Error("Choose a reference file up to 64 KiB.");
      const input = readReferences(await file.text(), pipeline, data.pairs);
      if (
        Object.entries(input.marks).some(
          ([id, mark]) =>
            currentMarks[id].trim() &&
            percent(currentMarks[id]) !== Number(mark),
        )
      )
        throw Error(
          "A mark conflicts with your current entries. Clear marks before replacing them.",
        );
      setMarks((previous) => ({ ...previous, ...input.marks }));
      setRange(input.tolerance);
    } catch (e) {
      setError(
        e instanceof Error && !(e instanceof SyntaxError)
          ? e.message
          : "Choose a valid GradeLLM reference JSON file.",
      );
    } finally {
      setLoading(false);
    }
  }
  return (
    <details className="rounded-xl border border-line bg-surface-muted p-3 sm:p-4">
      <summary className="cursor-pointer font-semibold text-accent">
        Compare with instructor scores
      </summary>
      <div className="mt-3 space-y-3">
        <p className="text-xs leading-relaxed text-ink-muted">
          Enter your own marks as percentages. Accuracy includes submissions
          with two pipeline grades and an instructor mark. These marks stay in
          this tab and do not change grades. Choose Save references before
          closing the comparison or switching versions.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex flex-wrap items-center gap-2 text-xs font-medium">
            Tolerance (percentage points)
            <TextInput
              aria-invalid={tolerance === null}
              disabled={loading}
              inputMode="decimal"
              className="max-w-20"
              value={range}
              onChange={(e) => setRange(e.target.value)}
            />
          </label>
          <label className="cursor-pointer rounded-lg border border-line-strong bg-surface px-3 py-2 text-xs font-medium focus-within:ring-2 focus-within:ring-accent">
            Load references
            <input
              className="sr-only"
              disabled={loading}
              type="file"
              accept="application/json,.json"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void load(file);
              }}
            />
          </label>
        </div>
        {error && (
          <p role="alert" className="text-bad">
            {error}
          </p>
        )}
        {(invalid || tolerance === null) && (
          <p role="alert" className="text-bad">
            Enter marks and tolerance as numbers from 0 to 100.
          </p>
        )}
        <p role="status" className="rounded-lg bg-surface p-2 text-xs">
          {scores.count} of {data.matched} pairs scored ·{" "}
          {data.matched - scores.marked} missing marks ·{" "}
          {scores.marked - scores.count} missing grade pairs
          {(scores.count < data.matched || data.truncated) && (
            <span className="mt-1 block text-warn">
              Partial coverage. Accuracy includes only the scored pairs shown
              here.
            </span>
          )}
        </p>
        {scores.count > 0 && tolerance !== null && !invalid && (
          <table className="w-full text-end text-xs">
            <caption className="sr-only">
              Accuracy against instructor scores
            </caption>
            <thead>
              <tr>
                <th className="text-start">Measure</th>
                <th>v{data.baseline.version}</th>
                <th>v{data.candidate.version}</th>
              </tr>
            </thead>
            <tbody>
              {[
                [
                  "Mean absolute error",
                  ...[scores.baseline, scores.candidate].map((m) =>
                    m?.meanAbsoluteError.toFixed(2),
                  ),
                ],
                [
                  "Mean signed error",
                  signed(scores.baseline!.bias),
                  signed(scores.candidate!.bias),
                ],
                [
                  "Within tolerance",
                  ...[scores.baseline, scores.candidate].map(
                    (m) => m?.within + " / " + scores.count,
                  ),
                ],
              ].map(([label, a, b]) => (
                <tr key={label} className="border-t border-line">
                  <th scope="row" className="py-2 text-start font-normal">
                    {label}
                  </th>
                  <td>{a}</td>
                  <td>{b}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="text-xs text-ink-muted">
          Errors are in percentage points. A positive signed error means the
          pipeline scored higher than the instructor.
        </p>
        <div className="max-h-72 overflow-auto rounded-lg bg-surface p-2">
          {scores.rows.map((row) => (
            <div
              key={row.submission}
              className="flex flex-wrap items-center gap-2 border-b border-line py-2 last:border-0"
            >
              <label className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-mono" title={row.submission}>
                  {row.submission.slice(0, 8)}
                </span>
                <TextInput
                  className="max-w-20"
                  disabled={loading}
                  value={currentMarks[row.submission]}
                  aria-label={"Instructor score for " + row.submission}
                  placeholder="0–100"
                  inputMode="decimal"
                  aria-invalid={
                    !!currentMarks[row.submission].trim() &&
                    row.reference === null
                  }
                  onChange={(e) =>
                    setMarks({ ...marks, [row.submission]: e.target.value })
                  }
                />
              </label>
              {row.reference !== null && (
                <span className="ms-auto text-xs">
                  v{data.baseline.version} {signed(row.baseline)} · v
                  {data.candidate.version} {signed(row.candidate)}
                </span>
              )}
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={disabled}
            onClick={() =>
              download(
                "references",
                references(pipeline, currentMarks, tolerance!),
              )
            }
          >
            Save references
          </Button>
          <Button
            disabled={disabled || !scores.count}
            onClick={() =>
              download("comparison", {
                format: "gradellm.comparison.v1",
                created: new Date().toISOString(),
                pipeline,
                tolerance,
                results: scores,
                comparison: data,
              })
            }
          >
            Export report
          </Button>
          <Button
            disabled={loading}
            onClick={() => {
              setMarks({});
              setError("");
            }}
          >
            Clear marks
          </Button>
        </div>
        <p className="text-xs text-ink-muted">
          Downloads contain submission IDs and marks. Keep these files private.
        </p>
      </div>
    </details>
  );
}

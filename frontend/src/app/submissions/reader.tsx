"use client";
import { useState, useMemo, useRef, useEffect, memo } from "react";
import { ChevronUp, ChevronDown, Search, WrapText } from "lucide-react";
import clsx from "clsx";

type Props = {
  text: string;
  truncated: boolean;
  path: string;
  language: string;
  description: string;
};

const tokens =
  /(#[^\n]*|\/\/[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b(?:class|function|async|await|def|const|let|var|return|yield|import|export|from|pass|with|as|new|type|try|finally|raise|except|public|private|throw|if|else|elif|for|while|in|not|or|and|break|continue|None|True|False|false|true|null|self|this)\b|\b\d+(?:\.\d+)?\b|\b[a-zA-Z_]\w*(?=\())/g;
const CodeLine = memo(function CodeLine({
  line,
  syntax,
}: {
  line: string;
  syntax: boolean;
}) {
  if (!line) return <> </>;
  if (!syntax || line.length > 1000) return <>{line}</>;
  return (
    <>
      {line.split(tokens).map((token, i, parts) => {
        if (i % 2 === 0) return token;
        const style =
          token.startsWith("#") || token.startsWith("//")
            ? "text-ink-faint italic"
            : token.startsWith('"') || token.startsWith("'")
              ? "text-accent"
              : /^\d/.test(token)
                ? "text-warn"
                : parts[i + 1]?.startsWith("(")
                  ? "font-medium text-ink"
                  : "text-annotate";
        return (
          <span key={i} className={style}>
            {token}
          </span>
        );
      })}
    </>
  );
});

export function FileReader({
  text,
  truncated,
  path,
  language,
  description,
}: Props) {
  const [wrap, setWrap] = useState(true);
  const [query, setQuery] = useState("");
  const [index, select] = useState(0);
  const lines = useMemo(() => {
    const result = text.replace(/\r\n?/g, "\n").split("\n");
    if (result.at(-1) === "") result.pop();
    return result;
  }, [text]);
  const rows = useMemo(() => lines.slice(0, 1000), [lines]);
  const clipped = truncated || lines.length > rows.length;
  const code =
    /^(?:python|javascript|typescript|java|c|c\+\+|go|rust|php|ruby)$/i.test(
      language,
    );
  const matches = useMemo(() => {
    if (!query) return [];
    const term = query.toLowerCase();
    return rows.flatMap((line, i) =>
      line.toLowerCase().includes(term) ? [i] : [],
    );
  }, [query, rows]);
  const active = matches[index];
  const viewport = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (active === undefined || !viewport.current) return;
    const el = viewport.current;
    const selected = el.children[active] as HTMLElement;
    if (selected) el.scrollTop = selected.offsetTop - el.clientHeight / 3;
  }, [active]);
  function step(by: number) {
    if (matches.length) select((index + by + matches.length) % matches.length);
  }
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs text-ink-muted">
        <span>
          {description} · {rows.length} {rows.length === 1 ? "line" : "lines"}
          {clipped ? " shown" : ""}
        </span>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <label className="flex min-w-0 items-center gap-2 rounded-md border border-line bg-surface-sunken px-2 focus-within:border-accent">
            <Search size={14} aria-hidden className="shrink-0" />
            <input
              type="search"
              placeholder="Find in file"
              aria-label="Find in file"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                select(0);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  step(e.shiftKey ? -1 : 1);
                }
              }}
              className="h-8 w-28 bg-transparent text-ink shadow-none placeholder:text-ink-faint focus-visible:!shadow-none focus-visible:outline-none"
            />
          </label>
          {query && (
            <div className="flex items-center gap-0.5">
              <span aria-live="polite" className="me-1">
                {matches.length
                  ? index + 1 + " of " + matches.length
                  : "No matching lines"}
              </span>
              <button
                type="button"
                aria-label="Previous matching line"
                disabled={!matches.length}
                onClick={() => step(-1)}
                className="rounded p-1.5 hover:bg-surface-muted disabled:opacity-50"
              >
                <ChevronUp size={15} aria-hidden />
              </button>
              <button
                type="button"
                aria-label="Next matching line"
                disabled={!matches.length}
                onClick={() => step(1)}
                className="rounded p-1.5 hover:bg-surface-muted disabled:opacity-50"
              >
                <ChevronDown size={15} aria-hidden />
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={() => setWrap(!wrap)}
            aria-pressed={wrap}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 hover:text-ink aria-pressed:bg-surface-muted aria-pressed:text-ink"
          >
            <WrapText size={15} aria-hidden />
            Wrap lines
          </button>
        </div>
      </div>
      {rows.length ? (
        <div
          ref={viewport}
          tabIndex={0}
          role="region"
          aria-label={"File preview for " + path}
          className="relative max-h-[58vh] overflow-auto py-3 font-mono text-[13px] leading-[1.75]"
          dir="ltr"
        >
          {rows.map((line, i) => (
            <div
              key={i}
              className={clsx(
                "grid grid-cols-[3.25rem_minmax(0,1fr)]",
                i === active ? "bg-accent-soft" : "hover:bg-surface-muted",
              )}
            >
              <span
                aria-hidden
                className="select-none pe-4 text-end text-xs leading-[23px] text-ink-faint"
              >
                {i + 1}
              </span>
              <code
                dir="auto"
                className={clsx(
                  "pe-4 font-mono [tab-size:4]",
                  wrap
                    ? "whitespace-pre-wrap [overflow-wrap:anywhere]"
                    : "whitespace-pre",
                )}
              >
                <CodeLine line={line} syntax={code} />
              </code>
            </div>
          ))}
        </div>
      ) : (
        <p className="p-6 text-sm text-ink-muted">Empty file.</p>
      )}
      {clipped && (
        <p className="border-t border-line px-4 py-2 text-xs text-ink-muted">
          This preview stops at 1,000 lines or 64 KiB, whichever comes first.
          Grading uses the original file.
        </p>
      )}
    </>
  );
}

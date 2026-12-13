"use client";

import { useId, useRef, useState } from "react";
import {
  Accessibility,
  Archive,
  AudioLines,
  Blocks,
  BookOpenText,
  Bot,
  Box,
  Braces,
  ChartNoAxesColumn,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  CodeXml,
  Copy,
  Database,
  DraftingCompass,
  FileQuestion,
  FileScan,
  Files,
  FileText,
  Fingerprint,
  FolderTree,
  Gauge,
  GitBranch,
  Languages,
  ListChecks,
  NotebookText,
  PanelsTopLeft,
  Presentation,
  ScanText,
  Search,
  SearchX,
  ShieldCheck,
  Smartphone,
  Table2,
  Terminal,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

import { SelectInput, TextInput } from "@/components/panels/form";
import { Card } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import type { Capabilities } from "@/lib/api";
import {
  workerTask,
  type WorkerName,
  type WorkerTask,
} from "@/lib/worker-tasks";
import styles from "./worker-directory.module.css";

type Worker = Capabilities["workers"][number];
const icons: Record<WorkerName, LucideIcon> = {
  "agent.langgraph": Bot,
  "archive.inspect": Archive,
  "asset.triage": FileQuestion,
  "bundle.inspect": Smartphone,
  "cad.inspect": DraftingCompass,
  "code.metrics": ChartNoAxesColumn,
  "code.python_ast": Braces,
  "code.risk": ShieldCheck,
  "data.profile": Database,
  "design.figma": PanelsTopLeft,
  "doc.markdown": BookOpenText,
  "doc.pdf": FileScan,
  "doc.statistics": FileText,
  "i18n.profile": Languages,
  "integrity.authorship": Fingerprint,
  "integrity.similarity": Files,
  "judge.agentic": CodeXml,
  "judge.panel": UsersRound,
  "judge.stage": GitBranch,
  "media.ocr": ScanText,
  "media.transcribe": AudioLines,
  "mesh.inspect": Box,
  "notebook.analyze": NotebookText,
  "rules.evaluate": ListChecks,
  "sandbox.tests": Terminal,
  "sheet.inspect": Table2,
  "slides.inspect": Presentation,
  "structure.inspect": FolderTree,
  "tests.defined": ClipboardCheck,
  "web.accessibility": Accessibility,
};

const labels = new Map(
  Object.entries({
    asset: "Per file",
    criterion: "Per criterion",
    submission: "Per submission",
    stage: "Per stage",
    model_3d: "3D model",
    config: "Configuration",
    mobile_app: "Mobile app",
    pdf: "PDF",
    cad: "CAD",
    unknown: "Unidentified file",
  }),
);

function readable(value: string) {
  return (
    labels.get(value) ??
    value.replace(/[._-]/g, " ").replace(/^./, (c) => c.toUpperCase())
  );
}

function describe(id: string): WorkerTask {
  return (
    workerTask(id) ?? [readable(id), "Custom worker on this installation."]
  );
}

function pricing(worker: Worker) {
  if (worker.costs_money) return "Metered";
  if (worker.name === "media.ocr" || worker.name === "media.transcribe")
    return "Provider rate";
  return "Unmetered";
}

const pageSize = 6;
const defaults = { query: "", scope: "", format: "", cost: "" };

export function WorkerDirectory({ workers }: { workers: Worker[] }) {
  const [filters, setFilters] = useState(defaults);
  const [page, setPage] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const controls = useRef<HTMLDivElement>(null);
  const filtered = Object.values(filters).some(Boolean);
  const terms = filters.query.trim().toLowerCase().split(/\s+/);
  const scopes = Array.from(new Set(workers.map((w) => w.scope)));
  const formats = Array.from(new Set(workers.flatMap((w) => w.accepts))).sort(
    (a, b) => readable(a).localeCompare(readable(b)),
  );
  const matches = workers
    .filter((worker) => {
      if (filters.scope && filters.scope !== worker.scope) return false;
      if (filters.cost && filters.cost !== pricing(worker)) return false;
      if (
        filters.format &&
        !(worker.accepts.length ? worker.accepts : ["any"]).includes(
          filters.format,
        )
      )
        return false;
      const [title, summary, example] = describe(worker.name);
      const fields = [
        worker.name,
        title,
        summary,
        example,
        worker.scope,
        readable(worker.scope),
        pricing(worker),
        ...worker.accepts,
        ...worker.accepts.map(readable),
      ]
        .join(" ")
        .toLowerCase();
      return terms.every((term) => fields.includes(term));
    })
    .sort((a, b) => describe(a.name)[0].localeCompare(describe(b.name)[0]));
  const pages = Math.ceil(matches.length / pageSize);
  const current = Math.min(page, Math.max(0, pages - 1));
  const start = current * pageSize;

  function update(change: Partial<typeof defaults>) {
    setFilters({ ...filters, ...change });
    setPage(0);
  }

  function clear() {
    update(defaults);
    controls.current?.querySelector("input")?.focus();
  }

  function goTo(index: number) {
    setPage(index);
    list.current?.focus({ preventScroll: true });
    list.current?.scrollIntoView({ block: "start" });
  }

  return (
    <Card
      title="Workers"
      subtitle="Open a task to find its worker ID, evidence and dependencies."
      action={
        <span role="status" className="text-[13px] tabular-nums text-ink-muted">
          {filtered
            ? matches.length + " of " + workers.length + " workers"
            : workers.length + " registered"}
        </span>
      }
    >
      <div
        className={styles.directory}
        role="region"
        aria-label="Worker directory"
      >
        {workers.length > 0 && (
          <div className={styles.controls} ref={controls}>
            <div className="relative min-w-0">
              <Search
                aria-hidden
                size={16}
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
              />
              <TextInput
                type="search"
                aria-label="Search workers"
                placeholder="Task, worker ID or evidence"
                className="ps-9"
                value={filters.query}
                onChange={(e) => update({ query: e.target.value })}
              />
            </div>
            <SelectInput
              aria-label="Worker input format"
              value={filters.format}
              onChange={(e) => update({ format: e.target.value })}
            >
              <option value="">All formats</option>
              {formats.map((format) => (
                <option key={format} value={format}>
                  {readable(format)}
                </option>
              ))}
              {workers.some((w) => !w.accepts.length) && (
                <option value="any">Format independent</option>
              )}
            </SelectInput>
            <SelectInput
              aria-label="Worker scope"
              value={filters.scope}
              onChange={(e) => update({ scope: e.target.value })}
            >
              <option value="">All scopes</option>
              {scopes.map((scope) => (
                <option key={scope} value={scope}>
                  {readable(scope)}
                </option>
              ))}
            </SelectInput>
            <SelectInput
              aria-label="Worker pricing"
              value={filters.cost}
              onChange={(e) => update({ cost: e.target.value })}
            >
              <option value="">All costs</option>
              {Array.from(new Set(workers.map(pricing))).map((cost) => (
                <option key={cost}>{cost}</option>
              ))}
            </SelectInput>
          </div>
        )}

        {!matches.length ? (
          <div className={styles.empty}>
            <SearchX size={24} aria-hidden />
            <strong>
              {workers.length ? "No matching workers" : "No workers registered"}
            </strong>
            {workers.length ? (
              <>
                <p>Try another task or remove a filter.</p>
                <button type="button" className={styles.link} onClick={clear}>
                  Clear worker filters
                </button>
              </>
            ) : (
              <p>
                Ask the operator to check the worker registry for this
                installation.
              </p>
            )}
          </div>
        ) : (
          <>
            <div className={styles.head} aria-hidden>
              <span>Task</span>
              <span>Input</span>
              <span>Scope</span>
              <span>Cost</span>
            </div>
            <ul
              className={styles.list}
              ref={list}
              tabIndex={-1}
              aria-label="Worker tasks"
            >
              {matches.slice(start, start + pageSize).map((worker) => (
                <WorkerRow
                  key={worker.name}
                  worker={worker}
                  workers={workers}
                />
              ))}
            </ul>
            {(filtered || pages > 1) && (
              <div className={styles.footer}>
                {filtered && (
                  <button type="button" className={styles.link} onClick={clear}>
                    Clear worker filters
                  </button>
                )}
                {pages > 1 && (
                  <nav aria-label="Worker pages" className={styles.pager}>
                    <span role="status">
                      {start + 1}–{Math.min(start + pageSize, matches.length)}{" "}
                      of {matches.length}
                    </span>
                    <button
                      type="button"
                      aria-label="Previous workers"
                      disabled={!current}
                      onClick={() => goTo(current - 1)}
                    >
                      <ChevronLeft size={17} aria-hidden />
                    </button>
                    <button
                      type="button"
                      aria-label="Next workers"
                      disabled={current + 1 >= pages}
                      onClick={() => goTo(current + 1)}
                    >
                      <ChevronRight size={17} aria-hidden />
                    </button>
                  </nav>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </Card>
  );
}

function WorkerRow({ worker, workers }: { worker: Worker; workers: Worker[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const toast = useToast();
  const [title, summary, example] = describe(worker.name);
  const Icon = Object.hasOwn(icons, worker.name)
    ? icons[worker.name as WorkerName]
    : Blocks;
  const cost = pricing(worker);
  const dependents = workers.filter((w) => w.depends_on.includes(worker.name));
  async function copy() {
    try {
      await navigator.clipboard.writeText(worker.name);
      toast.success("Worker ID copied");
    } catch {
      toast.info("Select the worker ID to copy it manually.");
    }
  }

  return (
    <li className={styles.row}>
      <button
        type="button"
        className={styles.trigger}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <span className={styles.icon}>
          <Icon size={18} strokeWidth={1.75} aria-hidden />
        </span>
        <span className={styles.task}>
          <strong>{title}</strong>
          <span>{summary}</span>
        </span>
        <span className={styles.meta}>
          <span>{worker.accepts.map(readable).join(", ") || "Any format"}</span>
          <span>{readable(worker.scope)}</span>
          <span className={styles.cost}>
            {cost !== "Unmetered" && <Gauge size={14} aria-hidden />}
            {cost}
          </span>
        </span>
        <ChevronDown className={styles.chevron} aria-hidden size={16} />
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <dl className={styles.details}>
            <div>
              <dt>Worker ID</dt>
              <dd>
                <code dir="ltr">{worker.name}</code>
                <button
                  type="button"
                  aria-label={"Copy worker ID " + worker.name}
                  onClick={() => void copy()}
                >
                  <Copy size={14} aria-hidden />
                </button>
              </dd>
            </div>
            <div>
              <dt>Version</dt>
              <dd>{worker.version}</dd>
            </div>
            {example && (
              <div>
                <dt>Example evidence key</dt>
                <dd>
                  <code dir="ltr">{example}</code>
                </dd>
              </div>
            )}
            <div>
              <dt>Dependencies</dt>
              <dd>
                {worker.depends_on
                  .map((name) => describe(name)[0])
                  .join(", ") || "None"}
              </dd>
            </div>
            {dependents.length > 0 && (
              <div>
                <dt>Used by</dt>
                <dd>{dependents.map((w) => describe(w.name)[0]).join(", ")}</dd>
              </div>
            )}
            {cost === "Provider rate" && (
              <div>
                <dt>Pricing</dt>
                <dd>Fees depend on the selected media provider.</dd>
              </div>
            )}
          </dl>
        )}
      </div>
    </li>
  );
}

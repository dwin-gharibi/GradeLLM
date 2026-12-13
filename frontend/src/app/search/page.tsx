"use client";

import { SceneHeader } from "@/components/extension-header";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";

import { SearchList, handleListKey } from "@/components/panels/search-list";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Paginated, type Run } from "@/lib/api";
import {
  rankHits,
  scoreMatch,
  type AssignmentRow,
  type LearnerRow,
  type RubricRow,
  type SearchHit,
  type SearchGroup,
} from "@/lib/panels";

import { Icon } from "@/components/icon";
import { useCohortAccess } from "@/components/cohort-controls";
import Link from "next/link";
const kinds = {
  all: "Everything",
  run: "Runs",
  learner: "Learners",
  assignment: "Assignments",
  rubric: "Rubrics",
  evidence: "Evidence",
};
const icons = {
  all: "search",
  run: "runs",
  learner: "learners",
  assignment: "assignments",
  rubric: "rubrics",
  evidence: "evidence",
};

export default function SearchPage() {
  const router = useRouter();
  const [raw, setRaw] = useState("");
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initial = params.get("q") ?? "";
    setRaw(initial);
    setQuery(initial);
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(raw), 200);
    return () => clearTimeout(timer);
  }, [raw]);

  const needle = query.trim();

  const { can } = useCohortAccess();
  const [scope, setScope] = useState<SearchGroup | "all">("all");
  const permitted = {
    all: true,
    run: can("run.read") || can("run.read_own"),
    learner: can("submission.read"),
    assignment: can("rubric.read") || can("submission.write"),
    rubric: can("rubric.read"),
    evidence: can("run.read"),
  };
  function endpoint(group: SearchGroup, route: string) {
    return needle && permitted[group] && (scope === "all" || scope === group)
      ? "/" + route + "/?search=" + encodeURIComponent(needle) + "&page_size=20"
      : null;
  }
  const learners = useSWR<Paginated<LearnerRow>>(
    endpoint("learner", "learners"),
    fetcher,
  );
  const assignments = useSWR<Paginated<AssignmentRow>>(
    endpoint("assignment", "assignments"),
    fetcher,
  );
  const rubrics = useSWR<Paginated<RubricRow>>(
    endpoint("rubric", "rubrics"),
    fetcher,
  );
  const runs = useSWR<
    Paginated<Run & { learner_name?: string; assignment_title?: string }>
  >(endpoint("run", "runs"), fetcher);
  const evidence = useSWR<
    { key: string; occurrences: number; latest_run: string }[]
  >(endpoint("evidence", "runs/evidence-keys"), fetcher);
  const hits = useMemo<SearchHit[]>(() => {
    if (!needle) return [];
    const found: SearchHit[] = [];

    for (const run of runs.data?.results ?? []) {
      const haystack = `${run.learner_name || ""} ${run.assignment_title || ""} ${run.submission} ${run.id} ${run.status} ${run.grade?.letter ?? ""}`;
      const score = scoreMatch(haystack, needle);

      found.push({
        id: run.id,
        group: "run",
        title: [run.id.slice(0, 8), run.learner_name, run.assignment_title]
          .filter(Boolean)
          .join(" · "),
        detail: `${run.status.replace(/_/g, " ")}${
          run.grade
            ? ` · ${run.grade.percentage.toFixed(1)}% · ${run.grade.letter}`
            : ""
        } · ${new Date(run.created_at).toLocaleDateString()}`,
        href: `/runs/${run.id}`,
        score,
      });
    }

    for (const learner of learners.data?.results ?? []) {
      found.push({
        id: learner.id,
        group: "learner",
        title: learner.display_name,
        detail: learner.email || "no email on file",
        href: `/learners/${learner.id}`,
        score: Math.max(
          scoreMatch(learner.display_name, needle),
          scoreMatch(learner.email, needle),
        ),
      });
    }

    for (const assignment of assignments.data?.results ?? []) {
      found.push({
        id: assignment.id,
        group: "assignment",
        title: assignment.title,
        detail: assignment.slug,
        href: `/assignments/${assignment.id}`,
        score: Math.max(
          scoreMatch(assignment.title, needle),
          scoreMatch(assignment.slug, needle),
        ),
      });
    }

    for (const rubric of rubrics.data?.results ?? []) {
      found.push({
        id: rubric.id,
        group: "rubric",
        title: `${rubric.title} · v${rubric.version}`,
        detail: `${rubric.slug} · ${rubric.criteria?.length ?? 0} criteria${
          rubric.is_locked ? " · frozen" : ""
        }`,
        href: `/settings/rubrics?rubric=${rubric.id}`,
        score: Math.max(
          scoreMatch(rubric.title, needle),
          scoreMatch(rubric.slug, needle),
        ),
      });
    }

    for (const entry of evidence.data ?? []) {
      const { key } = entry;
      const score = scoreMatch(key, needle);

      found.push({
        id: key,
        group: "evidence",
        title: key,
        detail: `${entry.occurrences} occurrence${entry.occurrences === 1 ? "" : "s"} · Open latest run`,
        href:
          "/evidence?run=" +
          entry.latest_run +
          "&key=" +
          encodeURIComponent(key),
        score,
      });
    }

    return rankHits(found, scope === "all" ? 6 : 20);
  }, [
    needle,
    runs.data,
    learners.data,
    assignments.data,
    rubrics.data,
    evidence.data,
    scope,
  ]);

  useEffect(() => setActive(0), [hits.length, needle]);

  const listId = "search-results";
  const resources = [runs, learners, assignments, rubrics, evidence];
  const busy = raw.trim() !== needle || resources.some((r) => r.isLoading);
  const failure = resources.find((r) => r.error)?.error;
  return (
    <div className="space-y-6">
      <SceneHeader scene="inspect">
        <h1 className="text-2xl font-semibold tracking-tight">Search</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Find runs, learners, assignments, rubrics and evidence. Use the arrow
          keys to move, Enter to open and Escape to clear.
        </p>
      </SceneHeader>

      <div className="panel p-4">
        <label htmlFor="search-input" className="label">
          Search everything
        </label>
        <input
          id="search-input"
          ref={inputRef}
          maxLength={255}
          type="text"
          role="combobox"
          aria-expanded={hits.length > 0}
          aria-controls={hits.length ? listId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={
            hits.length > 0 ? `${listId}-option-${active}` : undefined
          }
          value={raw}
          onChange={(event) => setRaw(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setRaw("");
              return;
            }
            if (raw.trim() !== needle) return;
            const next = handleListKey(event.key, active, hits.length);
            if (!next.handled) return;
            event.preventDefault();
            if (next.choose) router.push(hits[next.index].href);
            else setActive(next.index);
          }}
          placeholder="A learner, a run id, integrity.exact_duplicate…"
          className="mt-2 w-full rounded-xl border border-line-strong bg-surface-sunken px-4 py-3 text-base"
        />
        <div
          className="mt-3 flex flex-wrap gap-1"
          aria-label="Search in"
          role="group"
        >
          {(Object.keys(kinds) as (keyof typeof kinds)[])
            .filter((k) => permitted[k])
            .map((k) => (
              <button
                type="button"
                key={k}
                aria-pressed={scope === k}
                onClick={() => {
                  setScope(k);
                  inputRef.current?.focus();
                }}
                className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-[13px] font-medium hover:bg-surface-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
              >
                <Icon name={icons[k]} size={15} />
                {kinds[k]}
              </button>
            ))}
        </div>
      </div>

      {failure && <ErrorNote error={failure} />}
      {!needle ? (
        <Card title="Browse the workspace">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {(["run", "learner", "assignment", "rubric", "evidence"] as const)
              .filter((k) => permitted[k])
              .map((k) => (
                <Link
                  className="well flex items-center gap-3 p-3 text-sm font-medium hover:border-accent"
                  href={"/" + icons[k]}
                  key={k}
                >
                  <Icon name={icons[k]} />
                  {kinds[k]}
                  <Icon
                    name="chevron-right"
                    className="ms-auto rtl:rotate-180"
                  />
                </Link>
              ))}
          </div>
        </Card>
      ) : busy && hits.length === 0 ? (
        <Loading />
      ) : failure && hits.length === 0 ? null : hits.length === 0 ? (
        <Card>
          <Empty>Nothing matches “{needle}”.</Empty>
        </Card>
      ) : (
        <Card
          title={`${hits.length} result${hits.length === 1 ? "" : "s"}`}
          subtitle={
            busy
              ? "Looking for more matches…"
              : scope === "all"
                ? "Up to six results in each group. Select a category to see more."
                : "Showing up to 20 matches."
          }
          flush
        >
          <div className="rounded-md border border-line">
            <SearchList
              hits={hits}
              active={active}
              onActiveChange={setActive}
              onChoose={(hit) => router.push(hit.href)}
              listId={listId}
            />
          </div>
        </Card>
      )}
    </div>
  );
}

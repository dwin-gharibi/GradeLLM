import { useEffect, useRef } from "react";
import useSWR from "swr";
import useSWRInfinite from "swr/infinite";
import {
  fetcher,
  type Paginated,
  type Run,
  type TimelineEntry,
} from "@/lib/api";
import { RUNNING_STATUSES } from "@/lib/panels";

export interface RunChoice extends Run {
  learner_name?: string;
  assignment_title?: string;
}

export function activeRun(run?: Run) {
  return RUNNING_STATUSES.some((status) => status === run?.status);
}

export function useInspectorTimeline(id: string | null, run?: Run) {
  const live = activeRun(run);
  const timeline = useSWR<TimelineEntry[]>(
    id ? "/runs/" + encodeURIComponent(id) + "/timeline/" : null,
    fetcher,
    { refreshInterval: live ? 5000 : 0 },
  );
  const polling = useRef<string | null>(null);
  const { mutate } = timeline;
  useEffect(() => {
    if (id && run && !live && polling.current === id) void mutate();
    polling.current = live ? id : null;
  }, [id, run, live, mutate]);
  return timeline;
}

export function runLabel(run: RunChoice) {
  return [
    run.id.slice(0, 8),
    run.learner_name,
    run.assignment_title,
    run.status.replaceAll("_", " "),
    run.grade ? run.grade.percentage.toFixed(1) + "%" : "",
    new Date(run.created_at).toLocaleString(),
  ]
    .filter(Boolean)
    .join(" · ");
}

export function useInspectorRuns() {
  const pages = useSWRInfinite<Paginated<RunChoice>>(
    (page, previous) =>
      previous && !previous.next
        ? null
        : "/runs/?ordering=-created_at&page_size=25&page=" + (page + 1),
    fetcher,
  );
  const all = pages.data?.flatMap((page) => page.results) ?? [];
  const options = [...new Map(all.map((row) => [row.id, row])).values()];
  return {
    ...pages,
    options,
    hasMore: !!pages.data?.at(-1)?.next,
    loadMore: () => pages.setSize((pages) => pages + 1),
  };
}

export function linkSelection(selection: Record<string, string>) {
  const url = new URL(window.location.href);
  for (const [key, id] of Object.entries(selection)) {
    if (id) url.searchParams.set(key, id);
    else url.searchParams.delete(key);
  }
  window.history.replaceState(null, "", url);
}

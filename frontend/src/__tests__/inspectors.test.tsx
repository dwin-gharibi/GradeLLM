import type { ReactNode } from "react";
import {
  cleanup,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, expect, it, vi } from "vitest";

import ComparePage from "@/app/compare/page";
import EvidencePage from "@/app/evidence/page";
import { useInspectorTimeline } from "@/components/panels/inspector-runs";
import type { Run } from "@/lib/api";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(window.location.search),
}));
vi.mock("@/components/extension-header", () => ({
  SceneHeader: ({ children }: { children: ReactNode }) => children,
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

function wrapper({ children }: { children: ReactNode }) {
  return (
    <SWRConfig value={{ provider: () => new Map(), shouldRetryOnError: false }}>
      {children}
    </SWRConfig>
  );
}

function run(id: string) {
  return {
    id,
    status: "completed",
    created_at: "2026-01-01T10:00:00Z",
    criterion_scores: [],
    grade: null,
  };
}

function timeline(id: string) {
  return ["judge.units", "judge.units.consensus"].map((key) => ({
    id: id + key,
    key,
    producer: "judge.panel@1",
    summary: id + " " + key,
    modality: "judge",
    kind: "observation",
    severity: "info",
    confidence: 0.9,
  }));
}

function serveRuns() {
  const state = { ids: ["first", "second"], missing: "" };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = String(input);
    if (path.endsWith("/me/")) return Response.json({ permissions: [] });
    if (path.includes("/runs/?"))
      return Response.json({ results: state.ids.map(run), next: null });
    const match = path.match(/\/runs\/([^/]+)\/(timeline\/)?$/);
    if (!match) throw new Error("Unexpected request " + path);
    const id = match[1];
    if (id === state.missing)
      return Response.json({ detail: "Run missing" }, { status: 404 });
    return Response.json(match[2] ? timeline(id) : run(id));
  });
  return state;
}

it("pins the inspected run when refresh adds a newer result", async () => {
  const state = serveRuns();
  window.history.replaceState(null, "", "/evidence");
  const user = userEvent.setup();
  render(<EvidencePage />, { wrapper });
  await screen.findByText("first judge.units");
  state.ids.unshift("newest");
  await user.click(screen.getByRole("button", { name: "Refresh" }));
  await screen.findByRole("option", { name: /newest/ });
  expect(screen.getByLabelText("Run")).toHaveValue("first");
  expect(screen.getByText("first judge.units")).toBeVisible();
});

it("matches a linked key exactly and removes it on a run change", async () => {
  serveRuns();
  window.history.replaceState(null, "", "/evidence?run=first&key=judge.units");
  const user = userEvent.setup();
  const page = render(<EvidencePage />, { wrapper });
  await screen.findByText("first judge.units");
  expect(screen.queryByText("first judge.units.consensus")).toBeNull();
  await user.selectOptions(screen.getByLabelText("Run"), "second");
  expect(window.location.search).toBe("?run=second");
  page.rerender(<EvidencePage />);
  await screen.findByText("second judge.units.consensus");
  expect(screen.queryByText("first judge.units")).toBeNull();
});

it("identifies a failed baseline and retries the linked run", async () => {
  const state = serveRuns();
  state.missing = "older";
  window.history.replaceState(null, "", "/compare?left=older&right=second");
  const user = userEvent.setup();
  render(<ComparePage />, { wrapper });
  await screen.findByText("Couldn’t load baseline run A");
  expect(screen.queryByText("Loading run…")).toBeNull();
  state.missing = "";
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByRole("heading", { name: "Criterion scores" });
  expect(screen.getByLabelText("Baseline run A")).toHaveValue("older");
  expect(screen.getByLabelText("Comparison run B")).toHaveValue("second");
});

it("collects the final observations when grading stops between polls", async () => {
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(Response.json([]))
    .mockResolvedValueOnce(Response.json(timeline("first")));
  const { result, rerender } = renderHook(
    (status: Run["status"]) => useInspectorTimeline("first", { status } as Run),
    { wrapper, initialProps: "running" as Run["status"] },
  );
  await waitFor(() => expect(result.current.data).toEqual([]));
  rerender("completed");
  await waitFor(() => expect(result.current.data).toEqual(timeline("first")));
});

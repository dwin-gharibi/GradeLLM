import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { VerdictDetail } from "@/components/panels/verdict-detail";
import type { RunEvidence } from "@/lib/test-results";

afterEach(cleanup);

const verdict: RunEvidence = {
  id: "verdict",
  key: "judge.units",
  kind: "judgment",
  criterion_key: "units",
  judge: "example/model",
  producer: "judge.panel",
  value: { score: 2, max_score: 3, reasoning: "Time units are missing." },
  summary: "",
  artifacts: {},
  cache_hit: false,
  confidence: 0.8,
  tokens_used: 217,
  cost_usd: "0.000012",
};

it("shows the recorded model and preserves small costs", () => {
  render(<VerdictDetail row={verdict} />);
  const article = screen.getByRole("article");
  expect(article).toHaveTextContent("example/model");
  expect(article).toHaveTextContent("2 / 3 pts");
  expect(article).toHaveTextContent("80% confidence");
  expect(article).toHaveTextContent("217 tokens");
  expect(article).toHaveTextContent("Recorded cost $0.000012");
});

it("does not infer a provider or claim an unpriced call was free", () => {
  render(
    <VerdictDetail
      row={{ ...verdict, judge: "claude-example", cost_usd: "0.000000" }}
    />,
  );
  const article = screen.getByRole("article");
  expect(article).toHaveTextContent("No cost recorded");
  expect(article).not.toHaveTextContent(/Anthropic|free|\$/i);
});

it("does not attribute original token usage or spend to a replay", () => {
  const original = "2026-10-01T09:00:00Z";
  const row = {
    ...verdict,
    cache_hit: true,
    artifacts: { ...verdict.artifacts, cached_produced_at: original },
  };
  render(<VerdictDetail row={row} />);
  const article = screen.getByRole("article");
  expect(article).toHaveTextContent("Cached verdict");
  expect(article.querySelector("time")).toHaveAttribute("datetime", original);
  expect(article).not.toHaveTextContent(/tokens|\$/);
});

it("distinguishes an offline preview from an unpriced model call", () => {
  render(
    <VerdictDetail
      row={{
        ...verdict,
        judge: "",
        value: { judge: "heuristic-v1" },
        tokens_used: 0,
        cost_usd: "0",
      }}
    />,
  );
  const article = screen.getByRole("article");
  expect(article).toHaveTextContent("Offline preview using local rules");
  expect(article).toHaveTextContent("No reasoning was recorded.");
  expect(article).not.toHaveTextContent(/token|cost/i);
});

it("keeps incomplete evidence distinct from an actual model ID", () => {
  render(
    <VerdictDetail
      row={{
        ...verdict,
        judge: "",
        value: {},
        summary: "One unit is missing.",
        tokens_used: 0,
      }}
    />,
  );
  const article = screen.getByRole("article");
  expect(article).toHaveTextContent("Model not recorded");
  expect(article).toHaveTextContent("One unit is missing.");
  expect(article).toHaveTextContent("Token count not recorded");
  expect(article).not.toHaveTextContent("judge.panel");
});

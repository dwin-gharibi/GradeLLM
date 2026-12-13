import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { JudgeDescription } from "@/lib/api";
import { JudgePicker, panelDefaults } from "@/components/judge-picker";

const model: JudgeDescription = {
  name: "litellm",
  model: "example/text",
  provider: "litellm",
  deterministic: false,
  costs_money: true,
  supports_structured_output: true,
  available: true,
  reason: "",
};
const offline = {
  ...model,
  name: "heuristic",
  model: "heuristic-v1",
  provider: "heuristic",
  deterministic: true,
  costs_money: false,
};

function Picker({
  usable = [offline, model],
  limit,
}: {
  usable?: JudgeDescription[];
  limit?: number;
}) {
  const [choice, setChoice] = useState<string[] | null>(null);
  return (
    <JudgePicker
      usable={usable}
      defaults={panelDefaults(["litellm"], usable)}
      choice={choice}
      onChange={setChoice}
      limit={limit}
      scope={limit ? "assignment" : undefined}
    />
  );
}

describe("Judge selection", () => {
  it("never substitutes local rules for an unavailable model", () => {
    expect(panelDefaults(["litellm", "heuristic"], [offline])).toEqual({
      selected: [],
      missing: ["litellm"],
    });
    render(<Picker usable={[offline]} />);
    expect(screen.getByText(/No language models are available/)).toBeVisible();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
  });

  it("shows the configured model and preserves a deliberate empty choice", async () => {
    const user = userEvent.setup();
    render(<Picker />);
    const live = screen.getByRole("checkbox", {
      name: /LiteLLM.*example\/text/,
    });
    const local = screen.getByRole("checkbox", { name: /heuristic.*Offline/ });
    expect(live).toBeChecked();
    await user.click(live);
    expect(live).not.toBeChecked();
    expect(screen.getByText(/Select a judge/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Use defaults" }));
    expect(live).toBeChecked();
    await user.click(local);
    expect(local).toBeChecked();
    expect(live).not.toBeChecked();
    await user.click(live);
    expect(local).not.toBeChecked();
    expect(live).toBeChecked();
  });

  it("keeps selected judges when a model search has no matches", async () => {
    const user = userEvent.setup();
    const others = ["a", "b", "c", "d"].map((name) => ({ ...model, name }));
    render(<Picker usable={[offline, model, ...others]} />);
    await user.type(screen.getByRole("searchbox"), "unknown");
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    expect(screen.getByRole("checkbox", { name: /^litellm/ })).toBeChecked();
  });

  it("enforces assignment limits while allowing switches to and from offline rules", async () => {
    const user = userEvent.setup();
    const second = { ...model, name: "second" };
    render(<Picker usable={[model, second, offline]} limit={1} />);
    expect(screen.getByText("1 assignment default")).toBeVisible();
    const other = screen.getByRole("checkbox", { name: /^second/ });
    const local = screen.getByRole("checkbox", { name: /heuristic/ });
    expect(other).toBeDisabled();
    await user.click(local);
    expect(other).toBeEnabled();
    await user.click(other);
    expect(other).toBeChecked();
    expect(local).not.toBeChecked();
    expect(screen.getAllByRole("checkbox", { checked: true })).toHaveLength(1);
  });
});

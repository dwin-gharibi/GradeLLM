import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ConfigField } from "@/components/panels/config-field";
import { configuration } from "@/lib/configuration";
import { gateway } from "@/lib/gateway";
import { ToastProvider } from "@/components/ui/toast";
import { AssignmentEditor } from "@/components/panels/assignment-editor";
import { DryRunConsole } from "@/components/panels/rule-editor";
import { FeatureSwitches } from "@/app/settings/configuration/feature-switches";
import {
  draftValue,
  fieldProblem,
  matches,
  payloads,
  updateDraft,
} from "@/app/settings/configuration/draft";

const saved = { "grading.seed": 7, "policy.late.grace_hours": 24 };
const resolved = { ...saved, "grading.excluded_workers": ["audio"] };

describe("workspace and assignment overrides", () => {
  it("sends only edits to PATCH and carries unrelated overrides into assignment saves", () => {
    const draft = updateDraft(
      {},
      "grading.seed",
      { kind: "inherit" },
      resolved,
      saved,
    );
    const next = updateDraft(
      draft,
      "grading.run_budget_usd",
      { kind: "set", value: null },
      resolved,
      saved,
    );
    expect(
      draftValue(next, "grading.seed", resolved, { "grading.seed": 0 }),
    ).toBe(0);
    expect(payloads(next, saved)).toEqual({
      patch: { grading: { run_budget_usd: null } },
      complete: {
        grading: { run_budget_usd: null },
        policy: { late: { grace_hours: 24 } },
      },
      unset: ["grading.seed"],
    });
  });

  it("drops no-op resets, undo and edits returning to the original value", () => {
    const path = "grading.excluded_workers";
    const draft = updateDraft(
      {},
      path,
      { kind: "set", value: [] },
      resolved,
      saved,
    );
    expect(
      updateDraft(
        draft,
        path,
        { kind: "set", value: ["audio"] },
        resolved,
        saved,
      ),
    ).toEqual({});
    expect(
      updateDraft(draft, path, { kind: "inherit" }, resolved, saved),
    ).toEqual({});
    expect(updateDraft(draft, path, null, resolved, saved)).toEqual({});
  });

  it("allows optional blank limits while rejecting missing or invalid required numbers", () => {
    const limit = { type: "integer", minimum: 1, maximum: 100 };
    expect(fieldProblem("retention.audit_days", null, limit)).toBeUndefined();
    for (const value of [null, 0, 1.5, 101]) {
      expect(fieldProblem("quotas.runs_per_minute", value, limit)).toBeTruthy();
    }
    expect(fieldProblem("quotas.runs_per_minute", 100, limit)).toBeUndefined();
  });

  it("finds settings by a partial path, plain language or several words", () => {
    expect(matches("runs per minute", "quotas.runs_per_minute")).toBe(true);
    expect(matches("policy.late", "policy.late.grace_hours")).toBe(true);
    expect(matches("budget DAILY", "quotas.daily_budget_usd")).toBe(true);
    expect(matches("judge panel", "grading.seed")).toBe(false);
  });

  it("preserves commas in regular expressions when changing the list", () => {
    const onChange = vi.fn();
    render(
      <ConfigField
        path="privacy.extra_pii_patterns"
        label="extra pii patterns"
        value={[]}
        onChange={onChange}
        onClear={vi.fn()}
        onUndo={vi.fn()}
        source="deployment"
        previous=""
        inherited=""
        overridden={false}
        dirty={false}
        clearing={false}
      />,
    );
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "[0-9]{2,3}\n[A-Z]+" },
    });
    expect(onChange).toHaveBeenCalledWith(["[0-9]{2,3}", "[A-Z]+"]);
  });
});

describe("settings API requests", () => {
  it("preserves a precise deadline when only the assignment title changes", async () => {
    const due = "2026-10-04T19:30:26.400Z";
    const saved = vi.fn();
    const send = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ id: "a1" }) });
    vi.stubGlobal("fetch", send);
    render(
      <AssignmentEditor
        assignment={{
          id: "a1",
          title: "Week 1",
          slug: "week-1",
          instructions: "",
          description: "",
          due_at: due,
          late_penalty_per_day: 0.05,
          default_rubric: null,
          metadata: {},
        }}
        rubrics={[]}
        onChanged={saved}
      />,
    );
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Week one" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(saved).toHaveBeenCalledOnce());
    expect(JSON.parse(send.mock.calls[0][1].body)).toMatchObject({
      due_at: due,
      title: "Week one",
    });
  });

  it("tests the unsaved rule source and clears stale findings when facts change", async () => {
    const source = "- id: readme\n  assert: {fact: files, contains: README.md}";
    const results = [
      {
        id: "readme",
        passed: true,
        applicable: true,
        message: "Found README",
        detail: {},
      },
    ];
    const send = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ results }) });
    vi.stubGlobal("fetch", send);
    render(<DryRunConsole ruleSet={null} source={source} />);
    fireEvent.click(screen.getByRole("button", { name: "Run the rules" }));
    expect(await screen.findByText("Found README")).toBeInTheDocument();
    expect(send.mock.calls[0][0]).toContain("/rule-sets/preview/");
    expect(JSON.parse(send.mock.calls[0][1].body).source).toEqual(source);
    fireEvent.change(screen.getByLabelText("Facts"), {
      target: { value: "{}" },
    });
    expect(screen.queryByText("Found README")).toBeNull();
  });

  it("switches off an enabled flag even when the declared default is false", async () => {
    const key = "governance.auto-release";
    const send = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ key, enabled: false }),
    });
    vi.stubGlobal("fetch", send);
    const refresh = vi.fn(async () => {});
    render(
      <ToastProvider>
        <FeatureSwitches
          disabled={false}
          refresh={refresh}
          enabled={{ [key]: true }}
          flags={[
            {
              key,
              description: "Allow grade release",
              default_enabled: false,
              is_killed: false,
            },
          ]}
        />
      </ToastProvider>,
    );
    const control = screen.getByRole("switch", { name: key });
    expect(control).toBeChecked();
    fireEvent.click(control);
    await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
    expect(JSON.parse(send.mock.calls[0][1].body).enabled).toBe(false);
  });

  it("requests a forecast for the selected window", async () => {
    const send = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal("fetch", send);
    await gateway.forecast("month");
    expect(send.mock.calls[0][0]).toContain("/spend/forecast/?window=month");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("posts YAML under the API's yaml key with the version reason", async () => {
    const send = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ version: 4 }) });
    vi.stubGlobal("fetch", send);
    const yaml = "grading:\n  seed: 7";
    await configuration.import(yaml, "Restore grading settings");
    expect(send).toHaveBeenCalledWith(
      expect.stringContaining("/configuration/config/import/"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ yaml, reason: "Restore grading settings" }),
      }),
    );
  });
});

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { LandingPage } from "@/components/landing";
import { OnboardingChecklist } from "@/components/panels/onboarding";

vi.mock("@/lib/auth-options", () => ({
  useAuthOptions: () => ({
    data: {
      registration: true,
      password_login: true,
      key_login: true,
      password_reset: true,
    },
  }),
}));

describe("LandingPage", () => {
  it("renders public headline and sign-in/create-workspace CTAs", () => {
    render(<LandingPage />);
    expect(
      screen.getByRole("heading", { name: /From assignment to gradebook/i }),
    ).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(
      /^GradeLLM,\s*grade but lovely!$/,
    );
    expect(
      screen
        .getByRole("link", { name: "Create a workspace" })
        .getAttribute("href"),
    ).toBe("/signin/new");
    for (const signIn of screen.getAllByRole("link", { name: "Sign in" })) {
      expect(signIn.getAttribute("href")).toBe("/signin");
    }
    expect(
      screen
        .getByRole("link", { name: "Explore a grade" })
        .getAttribute("href"),
    ).toBe("#sample-grade");
    expect(
      screen.getByRole("region", { name: "Interactive grading example" }).id,
    ).toBe("sample-grade");
  });
});

describe("OnboardingChecklist", () => {
  it("renders setup steps when workspace has no rubrics or assignments", () => {
    render(
      <OnboardingChecklist
        stats={{
          submissions: 0,
          runs: 0,
          runs_by_status: {},
          awaiting_review: 0,
          mean_confidence: null,
          mean_score_pct: null,
          assignments: 0,
          rubrics: 0,
          learners: 0,
          flagged_integrity: 0,
        }}
      />,
    );
    expect(screen.getByText(/Get your workspace ready/i)).toBeTruthy();
    expect(screen.getAllByRole("link", { name: /Set up/i })).toHaveLength(3);
  });

  it("hides checklist once rubrics, assignments, and submissions exist", () => {
    const { container } = render(
      <OnboardingChecklist
        stats={{
          submissions: 2,
          runs: 1,
          runs_by_status: {},
          awaiting_review: 0,
          mean_confidence: 0.9,
          mean_score_pct: 85,
          assignments: 1,
          rubrics: 1,
          learners: 2,
          flagged_integrity: 0,
        }}
      />,
    );
    expect(container.firstChild).toBeNull();
  });
});

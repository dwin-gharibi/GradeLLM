import { describe, expect, it } from "vitest";
import {
  allocated,
  draftIssues,
  fromTemplate,
  newCheck,
  rubricPayload,
  splitPoints,
} from "@/lib/rubric-builder";

describe("Rubric drafts", () => {
  it("offers balanced, editable templates with unused slugs", () => {
    for (const key of ["writing", "project", "presentation"] as const) {
      const template = fromTemplate(key, []);
      const another = fromTemplate(key, [template.slug]);
      expect(another.slug).not.toEqual(template.slug);
      expect(draftIssues(another)).toEqual([]);
      expect(allocated(another.criteria)).toEqual(100);
    }
  });

  it("divides fractional points exactly, scales levels and leaves optional work alone", () => {
    const { criteria } = fromTemplate("writing", []);
    const optional = { ...criteria[0], is_optional: true, weight: 12 };
    const result = splitPoints([...criteria, optional], 100);
    expect(result.map((row) => row.weight)).toEqual([33.34, 33.33, 33.33, 12]);
    expect(result[0].score_anchors[0].score).toBe(33.34);
    expect(allocated(result)).toBe(100);
    expect(criteria[0].weight).toBe(40);
  });

  it("preserves advanced check configuration but excludes local and protected fields", () => {
    const draft = fromTemplate("project", []);
    draft.id = "locked";
    draft.is_locked = true;
    draft.grade_bands = [
      ["Pass", 0.5],
      ["Fail", 0],
    ];
    const config = {
      worker: "judge.panel",
      judges: ["judge-1"],
      nested: { a: true },
    };
    const check = { ...newCheck("judge", []), config, penalty: 4, bonus: 2 };
    draft.criteria[0].checks = [check];
    const body = rubricPayload(draft);
    expect(body.grade_bands).toEqual(draft.grade_bands);
    expect(body).not.toHaveProperty("slug");
    expect(body).not.toHaveProperty("is_locked");
    expect(body.criteria[0].checks[0]).toMatchObject({
      penalty: 4,
      bonus: 2,
      config,
    });
    expect(body.criteria[0].checks[0]).not.toHaveProperty("id");
    draft.criteria[0].checks = [{ ...check, configText: "{" }];
    expect(draftIssues(draft).join(" ")).toContain("Fix the JSON");
  });
});

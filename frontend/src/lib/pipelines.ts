import { request, type JudgeDescription } from "@/lib/api";

export type Grader = {
  title: string;
  judge: string;
  criterion: string;
  points: number;
};
export type Stage = { title: string; branches: Grader[] };
export type Pipeline = {
  title: string;
  stages: Stage[];
  judge_mode: string;
  pass_threshold: number;
  review_confidence_threshold: number;
};
export type Version = Pipeline & {
  id: string;
  slug: string;
  version: number;
  is_latest: boolean;
  total_points: number;
};

export function publish(draft: Pipeline, parent?: Version) {
  return request<Version>(
    parent ? `/pipelines/${parent.id}/versions/` : "/pipelines/",
    {
      method: "POST",
      body: JSON.stringify({
        title: draft.title,
        stages: draft.stages,
        judge_mode: draft.judge_mode,
        pass_threshold: draft.pass_threshold,
        review_confidence_threshold: draft.review_confidence_threshold,
      }),
    },
  );
}

export function starter(): Pipeline {
  return {
    title: "Software design review",
    judge_mode: "balanced",
    pass_threshold: 0.6,
    review_confidence_threshold: 0.6,
    stages: [
      {
        title: "Independent checks",
        branches: [
          {
            title: "Correctness",
            points: 45,
            judge: "heuristic",
            criterion:
              "Check the implementation against the requirements. Cite test results and identify unhandled edge cases.",
          },
          {
            title: "Maintainability",
            points: 35,
            judge: "heuristic",
            criterion:
              "Review module boundaries, cohesion and naming. Cite concrete examples of design decisions that affect future changes.",
          },
        ],
      },
      {
        title: "Final review",
        branches: [
          {
            title: "Documentation",
            points: 20,
            judge: "heuristic",
            criterion:
              "Check whether the documentation explains how to run the project and describes the design choices and limitations.",
          },
        ],
      },
    ],
  };
}

export function validate(draft: Pipeline, judges: JudgeDescription[]) {
  if (!draft.title.trim()) return "Enter a pipeline name.";
  for (const [i, stage] of draft.stages.entries()) {
    if (!stage.title.trim()) return `Name stage ${i + 1}.`;
    for (const [j, branch] of stage.branches.entries()) {
      const label = `Stage ${i + 1}, grader ${j + 1}`;
      if (!branch.title.trim()) return `${label} needs a name.`;
      if (!branch.criterion.trim())
        return `${label} needs grading instructions.`;
      if (
        !Number.isInteger(branch.points) ||
        branch.points < 1 ||
        branch.points > 1000
      )
        return `${label} needs 1 to 1,000 whole points.`;
      if (
        !judges.some((judge) => judge.name === branch.judge && judge.available)
      )
        return `Choose an available judge for ${branch.title} in stage ${i + 1}.`;
    }
  }
  return "";
}

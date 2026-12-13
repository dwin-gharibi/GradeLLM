import type { Scene } from "./grading-scene";
import { subjects } from "./page-scenes";
interface Topic {
  title: string;
  text: string;
  next: [Scene, Scene];
}

export const topics: Record<Scene, Topic> = {
  ...subjects,
  rubric: {
    title: "Rubric",
    text: "Give each criterion a clear description and a share of the points. Within each criterion, decide how much comes from tests and how much comes from judge scores. Preview the calculation before saving.",
    next: ["checklist", "judge"],
  },
  question: {
    title: "Question",
    text: "Describe what the learner should submit, how the solution should behave and which cases matter. For a programming exercise, include the expected file name and function signature so the tests can import it.",
    next: ["rubric", "input"],
  },
  input: {
    title: "Input",
    text: "A learner submits search.py for a binary search exercise. The rubric gives 50 points for correctness, 30 for efficiency and 20 for documentation.",
    next: ["checklist", "judge"],
  },
  score: {
    title: "Score",
    text: "The sample earns 45 out of 50 for correctness, 30 out of 30 for efficiency and 17 out of 20 for documentation. Together they add up to 92 out of 100.",
    next: ["trace", "review"],
  },
  checklist: {
    title: "Tests",
    text: "Nine of ten tests pass. For an empty list, the function returns 0 instead of −1. Each test is worth five points, so the learner earns 45 out of 50 for correctness.",
    next: ["trace", "score"],
  },
  judge: {
    title: "AI judge",
    text: "The AI judge checks each criterion against the learner’s work. It cites the lines that support its score. Read those lines before accepting a deduction.",
    next: ["compare", "review"],
  },
  inspect: {
    title: "Inspection",
    text: "Inspect the source of a finding. A missing image description can be traced to a line of HTML, while a notebook finding may point to a particular cell. Try a sample in Skill Lab.",
    next: ["checklist", "trace"],
  },
  connect: {
    title: "Connections",
    text: "Pick a source to import submissions or a destination to receive grading events. Give each destination only the events it needs and test it with synthetic data.",
    next: ["input", "archive"],
  },
  build: {
    title: "Extensions",
    text: "Use a skill to inspect one file or combine related inspections into a plugin. Administrators can also configure a read-only MCP reference tool with fixed arguments.",
    next: ["inspect", "team"],
  },
  team: {
    title: "Grader agents",
    text: "Give a lead agent a brief and assign only the tools it needs. Add specialists for tasks such as browser testing. A reviewer can use an inspection only when its profile grants that skill.",
    next: ["inspect", "trace"],
  },
  pipeline: {
    title: "Pipelines",
    text: "Group independent graders in the same stage to run them in parallel. Later stages can use earlier results. Choose the weights that determine the final grade.",
    next: ["queue", "score"],
  },
  metrics: {
    title: "Grade distribution",
    text: "Start with the number of graded submissions, then check where scores cluster. If many learners lose points on the same criterion, compare their evidence and revisit the rubric.",
    next: ["compare", "trace"],
  },
  files: {
    title: "Submissions",
    text: "An assignment connects the instructions and rubric to the submitted files. Each grading run records its own evidence so you can compare results across attempts.",
    next: ["pipeline", "trace"],
  },
  access: {
    title: "Access",
    text: "Check the active workspace before inviting a member. Select a role that matches their work. Give integrations a separate key with only the permissions they need.",
    next: ["people", "connect"],
  },
  settings: {
    title: "Configuration",
    text: "Start with workspace defaults. To set a different budget for one assignment, choose it under Apply settings to, change Budget per run and review the proposed change before saving.",
    next: ["access", "pipeline"],
  },
  review: {
    title: "Human review",
    text: "Review the reasons for a hold and open the linked evidence. Check the original work before releasing a grade or recording an adjustment.",
    next: ["trace", "results"],
  },
  people: {
    title: "Learners",
    text: "Open a learner’s portfolio to follow their work across assignments. Check the submitted files and compare grading runs to see how their work changed.",
    next: ["files", "compare"],
  },
  profile: {
    title: "Account",
    text: "Your login identifies you across workspaces. Check which organization is active before changing its settings or accessing a learner’s work.",
    next: ["access", "settings"],
  },
  archive: {
    title: "Exports",
    text: "Choose the records to export and wait for the archive to finish. Download it using the signed link before it expires. Keep learner data in an approved location.",
    next: ["queue", "access"],
  },
  results: {
    title: "Published results",
    text: "Only released grades count toward a scoreboard. Check the review queue for held grades that could still change the standings.",
    next: ["score", "review"],
  },
  queue: {
    title: "Work queue",
    text: "Follow the progress of a run through its stages. Check the worker and the last completed step before retrying a failed run.",
    next: ["pipeline", "trace"],
  },
  compare: {
    title: "Comparison",
    text: "Compare one criterion at a time. Check whether the submission, rubric version, test results or judge reasoning changed between runs.",
    next: ["inspect", "review"],
  },
  integrity: {
    title: "Shared files",
    text: "Shared files can come from starter code. Check the matching passages and assignment instructions before deciding whether to investigate.",
    next: ["flag", "review"],
  },
  flag: {
    title: "Review signals",
    text: "A flag directs an instructor to evidence that needs a closer look. Check the original work and record the decision before releasing a held grade.",
    next: ["integrity", "review"],
  },
  trace: {
    title: "Run evidence",
    text: "Open a criterion to see what contributed to the score. Follow the citation to a test result, file, tool call or judge response and compare it to the rubric.",
    next: ["judge", "review"],
  },
};

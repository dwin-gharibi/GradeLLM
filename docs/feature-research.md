# What to build next in GradeLLM

**Recommendation** — Start with an instructor-scored benchmark that runs before a new grading pipeline goes live. The highest-value question for a course owner is “Which grades would change, and which ones would be more accurate?” Follow it with learner appeals and independent moderation. These features could share the same evidence links, versioned references and audit history.

This is a proposal based on the project and the linked product documentation. The priorities are engineering judgments. No customer interviews or live comparisons between vendors informed the ranking.

## What the product can measure today

- [Pipeline comparison](grading-pipelines.md#compare-saved-versions) reads up to 100 recent shared submissions from existing runs. It can identify grade drift, pass/fail changes, missing grades, latency and recorded spend. The [instructor score panel](grading-pipelines.md#compare-with-instructor-scores) now compares both versions with independent marks, reports coverage and exports a local report. Shared benchmark datasets and isolated trial runs are still proposals.
- The [offline harness](evaluation-harness.md) can fail a build on accuracy or error thresholds. The [bundled fixture](../backend/tests/fixtures/benchmarks/golden_v1.json) has four examples. In a local run with the heuristic judge, all four had the expected pass/fail outcome, were inside their allowed ranges and had grounded citations. Mean absolute error was **0.2475** on a 0–1 scale. The [implementation](../backend/gradellm/evaluation/harness.py) compares each score with the midpoint of its permitted range. A wide range can accept a score far from its midpoint. These results are a smoke test. They cannot estimate live LLM performance or the correctness of cited reasoning.
- The console already supports human review, adjustments, saved pipelines, grader skills, agent traces and [interactive sandboxes](interactive-testing.md). The next improvements should connect these workflows.

## Ranked opportunities

| Priority | Proposed addition | User benefit | First acceptance test |
| --- | --- | --- | --- |
| 1 | Versioned course benchmarks | Try a new rubric or model on instructor-scored examples before release. | A changed grader flips a borderline result. The report identifies the criterion and reference score. No grade is published. |
| 2 | Criterion-level regrade requests | A learner can question a specific deduction and track the response. | A request links to the released rubric version, survives a rubric edit and closes with an explanation. Another learner cannot read it. |
| 3 | Blind second marking | Two instructors can score a sample independently and resolve disagreements. | A reviewer cannot see the other score, AI recommendation or hidden identity fields before submitting. A disagreement opens one adjudication record. |
| 4 | Agent tool approvals | Course owners can require a human decision before selected actions. | An expired approval never executes. Two workers processing one approval produce one recorded action. |
| 5 | Grader regression checks in pull requests | Developers can see changed cases and cost before merging a grader edit. | A synthetic regression fails the required check. Public logs contain aggregate counts only. |

### 1. Versioned benchmarks and a trial run

[Langfuse datasets](https://langfuse.com/docs/evaluation/experiments/datasets) track dataset versions. [LangSmith experiment comparison](https://docs.langchain.com/langsmith/compare-experiment-results) highlights improvements and regressions. [OpenAI’s grader guide](https://developers.openai.com/api/docs/guides/graders) recommends high-quality examples with expert judgments.

**First release.** Let an authorized instructor save a redacted, reviewed submission as a reference case. Record the rubric version, criterion-level scores or acceptable intervals, instructor explanation, evidence references and permission to retain the example. Freeze the selected cases as a version. Keep examples for tuning separate from a held-out evaluation set. Exclude cases without retention permission and remove identifiers from filenames and free text.

Choose a candidate and baseline on **Pipelines**. Show the expected number of calls and spending cap before enqueueing. Run both against the same version on the existing worker pools. Use a distinct evaluation record, exclude it from grade release, scoreboards, learner notifications and LMS delivery, and attribute spend to the requesting organization. Retry individual failed cases with an idempotency key scoped to organization, benchmark version, pipeline version, case and trial number.

**Report.** Show paired results with reference agreement, false passes, false failures, absolute score error, error outside acceptable intervals, missing evidence, incomplete cases, cost per case and p95 queue and execution time. Report sample sizes and uncertainty by file type, language and criterion. Count failures separately and block a green status when coverage is incomplete. Make repeated trials explicit and separate cached results from fresh model calls.

**Pilot.** Start with a single assignment and consenting instructors. Include near-threshold cases, a correct alternative solution, a missing file, and disagreements between tests and written feedback. Ask instructors to score the sample without seeing model scores. Set tolerances before running the comparison. A disagreement between the humans is useful information about rubric ambiguity.

### 2. Learner appeals with evidence

[Gradescope’s regrade workflow](https://guides.gradescope.com/hc/en-us/articles/22237994239885-Managing-Regrade-Requests) supports request windows, question-specific discussion and a closing response. In GradeLLM, attach the thread to the exact released grade and criterion. Keep internal notes separate from learner-visible messages. Check authenticated ownership on each request, including attachments. A shared scoreboard URL must never grant permission to submit or read an appeal.

Allow an instructor to uphold or adjust the score through the existing override mechanism. Show the previous mark, revised mark and reason. Deliver a correction once to each configured destination. Track time to resolution, reopened requests and changes per criterion. Use repeated disputes to flag unclear rubrics for review.

### 3. Independent moderation

[Gradescope anonymous grading](https://guides.gradescope.com/hc/en-us/articles/22020218026893-Anonymous-Grading) masks identifiers. [LangSmith annotation queues](https://docs.langchain.com/langsmith/annotation-queues) support side-by-side feedback. [Moodle marking workflow](https://docs.moodle.org/en/Using_Assignment) separates review and release.

Reuse GradeLLM’s anonymized export policy when presenting work for moderation. Remove identifying fields on the server, including paths and metadata. Warn that the work itself can contain identifiers. Randomize left and right when comparing two judge explanations. Sample both ordinary and low-confidence work to avoid a sample made entirely of failures. Record agreement before adjudication and show disagreement by criterion. Require separate identities for the first and second reviewer.

### 4. Approvals for specific agent calls

[Inspect AI tool approval](https://inspect.aisi.org.uk/approval.html) supports human review and policy-based approvers. GradeLLM could add a “request approval” choice beside permitted tools in agent profiles. A denied tool must stay denied. An approval should bind one permitted tool, exact arguments, workspace, run, profile version and expiry.

Suspend the task without holding a worker slot. Recheck membership, grants, argument digest and sandbox validity on resume. Expired or changed actions require a new decision. Report wait time, denied calls and duplicate deliveries. Keep the existing sandbox and egress restrictions in force.

### 5. Private regression checks

[Promptfoo’s GitHub Action](https://www.promptfoo.dev/docs/integrations/github-action/) demonstrates evaluating changes on pull requests. Start with the current CLI and synthetic versioned fixtures. Publish only counts, timing, cost and a link to an authenticated GradeLLM report. Keep live credentials and private submissions away from untrusted pull requests. Add the course benchmark as a separate protected job once the first feature is available.

## Rollout decision

Start with the read-only comparison report. Pilot shared reference sets with one course before expanding access. Require a deliberate promotion step and keep the prior version selectable. Measure whether the report prevents false passes or false failures on independently scored examples, how often runs finish within budget, and how long an instructor takes to explain a disputed score. Revisit the priorities after a course pilot.

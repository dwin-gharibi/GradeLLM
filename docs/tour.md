# GradeLLM in practice

Follow a class from submission to feedback. These screenshots use synthetic work from a practice workspace. You can try the [interactive examples](http://localhost:3000/) before signing in or open the [guides](http://localhost:3000/docs) directly.

[![Documentation with searchable topics, a grading diagram and task shortcuts.](assets/screenshots/documentation.jpg)](http://localhost:3000/docs)

[Preview the landing page](assets/screenshots/grading-overview.jpg) · [Open the instructor dashboard screenshot](assets/screenshots/overview.jpg)

Use the [class exercise](http://localhost:3000/docs/course) to compare three answers and catch a weak test. For an automated workflow, [upload a solution and its supporting files](multipart.md), [verify a signed release](http://localhost:3000/docs/webhooks) and [trace a missing notification](http://localhost:3000/docs/troubleshooting#notifications).

## Try one answer

Use **Judge anything** to test a criterion before you assign it to a class. Paste code in the editor or attach a file. Select a judge, check the maximum score and inspect the evidence the judge received. This produces a one-off assessment. **Grade work** saves the submission and result.

![Python example in the editor, with a grading question, judge selection and scoring controls.](../frontend/public/guides/judging-editor.jpg)

[Check supported inputs](http://localhost:3000/docs/inputs) · [Grade a Python assignment](first-evaluation.md)

## Decide what counts

The [rubric calculator](http://localhost:3000/#rubric-weights) keeps the answer fixed. Move one slider to see how the weights change the score. In **Rubrics**, edit the criterion, evidence sources, pass threshold and review rules. Preview the rubric before saving it. If a run already used this version, GradeLLM preserves it and saves a new one.

[See the weight controls](../frontend/public/guides/rubric-weights.jpg) · [Watch the total change](assets/animations/rubric-weights.gif)

![The rubric library shows a three-criterion rubric, its point allocation, version and pass threshold.](assets/screenshots/rubric-library.jpg)

## Follow a submission

Find the student in **Learners**. Open **Portfolio** to see how their work changed over time, or **Submissions** to open an individual attempt. Select a file to read the submitted code alongside its file list.

[![Learner directory showing the available portfolio and submission actions.](assets/screenshots/learner-directory.jpg)](http://localhost:3000/learners)

![An LRU cache submission with the Python implementation open beside its README and tests.](assets/screenshots/submission-reader.jpg)

For a connected class, [map the assignment and preview the import](integrations.md#collect-work) before turning on automatic grading.

## Review a result

Open [Compare runs](http://localhost:3000/compare) and select two attempts graded with the same rubric. In this example the second submission earned 8.95 more points for correctness. Expand **Correctness** to see how much each test or judge contributed. Use **Grading setup** to check whether the grader changed between runs.

![Two LRU cache submissions compared by correctness, documentation and code quality.](assets/screenshots/compare-runs.jpg)

Open **Breakdown** and select a criterion. The score ring shows the share of available points earned on that criterion. The table underneath shows how each source contributed. Select **Tests** to inspect a failed assertion.

![Breakdown shows the contribution of execution, static analysis, judges and rules to correctness.](assets/screenshots/score-breakdown.jpg)

Open **Judge arena** to check the reasoning. With a single responding judge, there is no second score to measure disagreement against. The [review demo](http://localhost:3000/#grade-review) walks through an example with two judges.

![One recorded verdict for correctness in the judge arena.](assets/screenshots/judge-arena.jpg)

If a learner’s answer needs a correction, save a reason with the override. For completed work awaiting manual release, open **Run actions** and select **Release the grade**. A private grade can be complete without appearing in the review queue. [Review and release guide](http://localhost:3000/docs/results).

## Return the grade

Read the feedback from the learner’s perspective. Check that each comment points to a test, a passage or a line of code they can revisit.

[![An example of feedback organized around the submitted work.](assets/screenshots/sample-feedback.jpg)](http://localhost:3000/#example)

Connect the original course to return results to its gradebook. Set up a separate destination for staff alerts, choose the event and restrict delivery to the intended assignments. Check the delivery log and confirm receipt in the destination.

![Import, delivery and notification choices in Integrations.](assets/screenshots/integration-routes.jpg)

[Configure a destination](integrations.md) · [Read the API examples](http://localhost:3000/docs/api)

![The course guide shows how a source, a grading assignment and a destination fit together.](assets/screenshots/connected-course.jpg)

## Check activity

Compare daily volumes, escalations, model spend or confidence. Switch the chart to a table for exact values.

![Fourteen days of grading activity in the practice workspace.](assets/screenshots/grading-activity.jpg)

For a specific run, check the [model gateway](platform.md#model-gateway) for recorded calls and costs. For an execution problem, check the [sandbox provider and worker settings](sandbox-targets.md).

| Model usage | Sandbox providers |
| --- | --- |
| [![Gateway activity in a practice workspace](assets/screenshots/gateway-usage.jpg)](platform.md#model-gateway) | [![Available runtime options for a grader](assets/screenshots/sandbox-providers.jpg)](sandbox-targets.md) |

## Refresh these screenshots

Use a disposable instance with only synthetic records. From `frontend/` in a test environment with the project's Playwright dependencies and Chromium, run `node scripts/gallery.mjs`. Set `BASE_URL` to the preview origin. For the workspace images, supply `GALLERY_TENANT` and a temporary `GRADELLM_KEY` for a practice class populated with `seed_demo` and `seed_cohort`. The reader example uses the fixture’s Ada Lovelace submission and `lru.py`. Set `CHROMIUM_PATH` if you use a system browser.

Set `OUT_DIR` to a temporary directory to review the captures first. The default destinations are [repository screenshots](assets/screenshots/) and [public guide images](../frontend/public/guides/). Check every image for private data before publishing. Remove the temporary key after capture. The [frontend guide](../frontend/README.md#check-a-change-in-docker) describes the container and browser setup.

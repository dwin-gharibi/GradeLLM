# Grading pipelines

Open **Grading → Pipelines** in the console. Select **New pipeline** for a
software design example. Select any grader to edit its instructions, judge
and maximum points. Use **Add grader** for parallel work and **Add stage**
for work that needs the preceding stage's scores. Move stages with the arrow
buttons. On small screens **Back to flow** returns to the selected grader.

The starter uses the offline heuristic. It averages measured signals and
doesn't interpret instructions. Choose an available LLM judge for qualitative
review. **Use … for all graders** applies that choice to every branch.
For recordings or images, choose a judge that supports the required media.
The judge catalogue indicates which models accept native media.

**Save pipeline** creates a locked rubric version. Select a submission and
choose **Run pipeline**. The result shows each grader's points and links to
the full evidence. Save any edits as a new version before running them.
A prior version can still be run. Requeue a run to evaluate all stages again.

## API example

Send the same bearer token and `X-Tenant` header you use for the rest of
`/api/v1/`. Check `GET /api/v1/judges/` for available judge names first.
This example uses the [LiteLLM Proxy setup](operations.md#grading-through-litellm-proxy) for text.

```http
POST /api/v1/pipelines/
Content-Type: application/json

{
  "title": "Service design",
  "stages": [
    {
      "title": "Independent checks",
      "branches": [
        {
          "title": "Correctness",
          "judge": "litellm-text",
          "criterion": "Check the requirements and cite evidence for each failed test.",
          "points": 50
        },
        {
          "title": "Design",
          "judge": "litellm-text",
          "criterion": "Assess module boundaries and justify the score with file references.",
          "points": 30
        }
      ]
    },
    {
      "title": "Documentation review",
      "branches": [
        {
          "title": "Accuracy",
          "judge": "litellm-text",
          "criterion": "Compare the documented guarantees to the implementation and the earlier findings.",
          "points": 20
        }
      ]
    }
  ]
}
```

The create response includes `id`, `slug`, `version`, `is_latest` and
`total_points`. To grade an existing submission with exactly this version,
send its UUID and the returned pipeline UUID.

```http
POST /api/v1/runs/
Content-Type: application/json

{"submission": "<submission UUID>", "rubric": "<pipeline UUID>"}
```

Poll `GET /api/v1/runs/{run.id}/` after the 202 response. Inspect
`/api/v1/runs/{run.id}/steps/` for each stage's scores and duration.
A run can finish in `needs_review`. Follow the normal review and release
process. To use the latest published version for a new upload, supply its
`rubric_slug` and `auto_evaluate: true` to `POST /api/v1/submissions/`.

| Endpoint under `/api/v1/` | Permission | Result |
| --- | --- | --- |
| `GET pipelines/` | `rubric.read` | Paginated versions in this organization, newest first |
| `GET pipelines/{id}/` | `rubric.read` | One immutable version |
| `POST pipelines/` | `rubric.write` | New pipeline and audit entry |
| `POST pipelines/{id}/versions/` | `rubric.write` | New version from the full edited definition. A stale parent returns 409 |
| `POST runs/` | `run.execute` | Queued evaluation of the selected version |

The console also checks `submission.read` and `run.read` to select a
submission and track a run. A cross-organization version lookup returns 404.

## Python SDK

Save the JSON definition above as `pipeline.json`. Set `GRADELLM_URL`,
`GRADELLM_API_KEY`, `GRADELLM_TENANT` and `SUBMISSION_ID` in your environment.

```python
import json
import os
from pathlib import Path

from gradellm_client import GradeLLM

definition = json.loads(Path("pipeline.json").read_text())
with GradeLLM() as client:
    version = client.publish_pipeline(**definition)
    result = client.run_pipeline(
        version["id"], submission=os.environ["SUBMISSION_ID"], wait=True
    )
    print(result.status, result.grade or result.error)
```

Pass `parent_id=version["id"]` to `publish_pipeline` with an edited definition
to publish the next version. Use `client.pipelines()` to iterate all versions
and `client.pipeline(version_id)` to fetch one. For a new submission,
`client.grade(path, assignment=assignment_slug, rubric_slug=version["slug"], wait=True)`
uses the latest version at upload time.

## Compare saved versions

Grade the same submission with two versions. On the newer version, choose
**Compare versions**. Select a baseline to see the latest finished run for
each shared submission. Follow a score to inspect its grade and evidence.
The filter highlights pass/fail changes and missing grades.

Use `GET /api/v1/pipelines/{id}/comparison/?baseline=1` or
`client.compare_pipeline(version_id, baseline=1)`. The baseline is an
earlier version number of the same pipeline and defaults to the previous
version. The endpoint requires `rubric.read`, `run.read` and `analytics.read`.
It only reads existing runs and makes no model calls.

- The sample covers the 100 most recent shared submissions by candidate run
  creation time. `truncated` indicates additional matches. In-flight runs are
  excluded. A failed rerun replaces an older successful result in this view.
- Both grades must exist for a score comparison. Changes are measured in
  percentage points, so versions can have different point totals. Mean
  absolute change shows the typical size of a shift even when increases
  and decreases cancel out.
- Timings start when the worker starts and exclude queue time. The median
  and nearest-rank 95th percentile use runs with both timestamps. Totals
  include cached, failed and cancelled runs. Cost reflects recorded usage.
- A score change measures drift. To measure accuracy, compare with
  instructor-scored examples from the intended course.

### Compare with instructor scores

In **Compare versions**, expand **Compare with instructor scores**. Enter
independent marks from 0 to 100 for matched submissions. Set a tolerance in
percentage points before comparing the two versions. The default is five.

- **Mean absolute error** gives each scored pair equal weight and ignores
  the direction of the error. Lower values indicate closer agreement.
- **Mean signed error** subtracts the instructor mark from each grade.
  A positive result suggests overgrading on this sample.
- **Within tolerance** includes the boundary. With a mark of 80 and a
  tolerance of five, grades from 75 through 85 count.

Both versions use the same denominator. A missing grade on either side
excludes the pair from both sets of metrics. The panel reports missing
marks, incomplete pairs and truncated coverage. A grade awaiting review
can still change. Check the run status before using a report to make a
decision.

**Save references** downloads a JSON file with the pipeline slug, tolerance,
submission IDs and entered percentages. **Load references** accepts a
`gradellm.references.v1` file up to 64 KiB with one to 100 marks. It
rejects duplicate submissions, conflicting scores, unknown submissions
and other pipelines. A successful import merges the marks and restores
the saved tolerance. **Export report** includes run IDs, recorded outcomes
and calculated errors. Keep both files private.

The browser keeps unsaved marks in memory for the current comparison.
Save before closing, switching versions or leaving the page. No model
calls, grade updates or delivery events result from these calculations.
Use a representative sample with independent marks. A small sample of
easy submissions cannot establish model reliability across courses.

## Execution and limits

- A definition has one to eight ordered stages. Each has one to four
  independent graders worth 1 to 1,000 whole points each. A grader's points
  count once. Scores of 40/50, 15/30 and 20/20 give 75/100 before any
  assignment adjustments.
- The evaluation worker collects evidence first. A stage uses a bounded
  thread pool inside the worker. Each judge receives the submission evidence,
  its own criterion and the previous stage's scores. Branches within one
  stage cannot read each other's answers.
- The existing queue placement policy applies. Keep workers for the
  `runner` and `grader` queues configured. Allow for up to four simultaneous
  judge requests per active pipeline run when sizing provider concurrency.
  Each call passes the spend guard. The run budget is checked between stages.
  In-flight calls may finish above a budget threshold.
- A missing verdict, refusal, unavailable judge or blocked input stops
  downstream grading. Completed evidence and recorded costs remain available.
  The failed run has no partial grade. Check the run error and evidence before
  requeuing.
- Redelivery reuses committed stages. The completion cache can reuse matching
  model requests. Rules and peer similarity are checked again on new runs.
  A submission without a recognized test command skips automatic sandbox
  startup. Instructor-defined test suites run independently.

## Adjust grading policy

Expand **Grading policy** before publishing. The API and Python SDK also
accept optional `pass_threshold` and `review_confidence_threshold` values
between 0 and 1, and a `judge_mode`. A new version inherits omitted options
from its parent. Organization and assignment configuration can cap panel
parallelism, select the media mode, set a spend ceiling and disable sharing
the previous stage's scores. Review [test results and judge explanations](interactive-testing.md)
from a run linked in the builder.

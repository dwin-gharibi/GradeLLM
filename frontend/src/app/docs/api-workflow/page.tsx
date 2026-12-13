import CodeSample from "../code-sample";
import Link from "../guide-link";
import { GuidePage, guideMetadata } from "../guide-page";

export const metadata = guideMetadata("api-workflow");

const prepare = `from gradellm_client import GradeLLM

with GradeLLM() as client:
    rubric = client.request("POST", "rubrics/", json={
        "slug": "sdk-visit-rubric",
        "title": "Explain a percentage increase",
        "total_points": 5,
        "criteria": [{
            "key": "change",
            "title": "Change in library visits",
            "weight": 5,
            "modality_weights": {"judge": 1},
            "judge_prompt": (
                "Award 2 for the increase of 30, 2 for 25%, "
                "and 1 for naming April's 120 as the denominator."
            ),
            "checks": [{"key": "read", "check_type": "judge"}],
        }],
    })
    print("Rubric", rubric["id"], flush=True)
    assignment = client.request("POST", "assignments/", json={
        "slug": "sdk-library-visits",
        "title": "Library visits (SDK practice)",
        "instructions": (
            "Visits rose from 120 in April to 150 in May. "
            "Explain the increase in visits and as a percentage."
        ),
        "default_rubric": rubric["id"],
    })
    print("Assignment", assignment["slug"], assignment["id"])`;

const submit = `import os
from uuid import UUID
from gradellm_client import GradeLLM, GradeLLMError, RateLimited

attempt = str(UUID(os.environ["GRADELLM_REQUEST_ID"]))
rubric = str(UUID(os.environ["GRADELLM_RUBRIC_ID"]))
answer = "The library recorded 30 more visits in May, a 25% increase."

try:
    with GradeLLM(timeout=30, max_retries=2) as client:
        saved = client.request("POST", "submissions/", json={
            "assignment": "sdk-library-visits",
            "grading_request_id": attempt,
            "auto_evaluate": False,
            "learner_name": "Practice learner",
            "external_learner_id": "sdk-practice-01",
            "files": [{"path": "answer.txt", "content": answer}],
        })
        submission = saved["submission"]["id"]
        print("Submission", submission, flush=True)

        started = client.request("POST", "runs/", json={
            "submission": submission,
            "rubric": rubric,
            "grading_request_id": attempt,
            "options": {
                "workers": ["judge.panel"],
                "judges": ["heuristic"],
            },
        })
        print("Run", started["run"]["id"], flush=True)
except RateLimited as exc:
    print("Rate limited. Retry-After (seconds):", exc.retry_after)
    raise SystemExit(2)
except GradeLLMError as exc:
    print("Request failed. Status:", exc.status)
    raise SystemExit(1)`;

const report = `import sys
from uuid import UUID
from gradellm_client import GradeLLM, GradeLLMError

run_id = str(UUID(sys.argv[1]))
with GradeLLM(timeout=30, max_retries=2) as client:
    try:
        run = client.wait_for(run_id, timeout=180)
    except TimeoutError:
        raise SystemExit(f"Still waiting. Resume with run {run_id}")

    print(run.id, run.status)
    if run.status in {"failed", "cancelled"} or run.grade is None:
        raise SystemExit("Inspect the run before attempting another grade.")

    grade = run.grade
    print("Points", grade.total_points, "/", grade.max_points)
    print("Released", grade.released_at or "No")
    if run.status == "needs_review" or grade.needs_human_review:
        print("Send for review", grade.review_reasons)
    for row in run.criterion_scores:
        print(row.key, row.points, "/", row.max_points)

    try:
        feedback = client.report(run.id)
    except GradeLLMError as exc:
        if exc.status != 404:
            raise
        raise SystemExit("Report unavailable. Check this run in the console.")

    print(feedback.summary)
    for item in feedback.weaknesses:
        print(item.body)
        for citation in item.citations:
            print(citation.modality, citation.key, citation.summary)`;

export default function Page() {
  return (
    <GuidePage slug="api-workflow">
      <h2 id="connect">Connect the Python client to a practice workspace</h2>
      <p>
        Follow one answer from the{" "}
        <Link href="/docs/judges#score-sample">library visits exercise</Link>{" "}
        through a saved grading run. The example uses the offline heuristic to
        verify the integration. Use a practice workspace with automatic release
        off, the judge panel enabled and a worker consuming the{" "}
        <code>grader</code> queue.
      </p>
      <p>
        In <Link href="/settings/access">Members &amp; API keys</Link>, issue a
        temporary service key for this workspace. Select{" "}
        <code>rubric.write</code> for creating the assignment and rubric and
        limiting the worker selection. Add <code>submission.write</code>,{" "}
        <code>submission.read</code>, <code>run.execute</code> and{" "}
        <code>run.read</code> for the two retryable writes and reading results.
        Leave release permission off.
      </p>
      <p>
        From the repository root, use Bash and Python 3.10 or newer. Replace the
        origin and workspace slug. The client adds <code>/api/v1/</code> to each
        path. Keep the key in the terminal session or a server-side secret
        store.
      </p>
      <CodeSample label="Bash · Install the SDK and check access">{`python3 -m venv .venv
source .venv/bin/activate
python -m pip install ./sdk/python
export GRADELLM_URL='https://grade.example.edu'
export GRADELLM_TENANT='practice'
read -rsp 'Service key: ' GRADELLM_API_KEY
echo
export GRADELLM_API_KEY

python - <<'PY'
from gradellm_client import GradeLLM
with GradeLLM() as client:
    me = client.request("GET", "me/")
    print(me["active_tenant"], me["permissions"])
PY`}</CodeSample>
      <p>
        Confirm the printed slug and scopes before creating anything. The SDK
        reads <code>GRADELLM_API_KEY</code>. The{" "}
        <Link href="/docs/api#authentication">curl examples</Link> use a
        different shell variable.
      </p>

      <h2 id="prepare">Create a five-point rubric and assignment once</h2>
      <p>
        Save this script as <code>prepare_visits.py</code> and run{" "}
        <code>python prepare_visits.py</code> once in a workspace where both
        slugs are unused. The assignment stores the exact rubric version by
        UUID. The upload will use the assignment slug.
      </p>
      <CodeSample label="Python · prepare_visits.py">{prepare}</CodeSample>
      <p>
        Keep the printed rubric UUID. If setup stops partway through, check{" "}
        <Link href="/rubrics">Rubrics</Link> and{" "}
        <Link href="/assignments">Assignments</Link> for the two slugs. Reuse
        the existing rubric ID to finish the assignment request. These setup
        requests have no grading retry key.
      </p>

      <h2 id="submit">Save the answer and start a single run</h2>
      <p>
        Generate a request ID once per intended attempt. Save it with the
        learner reference and rubric UUID before uploading. Keep the same values
        and service key if you need to retry.
      </p>
      <CodeSample label="Bash · Record the attempt">{`read -rp 'Rubric UUID from setup: ' GRADELLM_RUBRIC_ID
export GRADELLM_RUBRIC_ID
export GRADELLM_REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
echo "$GRADELLM_REQUEST_ID"`}</CodeSample>
      <p>
        Save the next script as <code>submit_visit.py</code> and run{" "}
        <code>python submit_visit.py</code>. The first response identifies the
        saved work. The second identifies the queued run. Store both IDs in your
        application.
      </p>
      <CodeSample label="Python · submit_visit.py">{submit}</CodeSample>
      <aside>
        <strong>Why make two requests?</strong> The SDK’s{" "}
        <code>client.grade()</code> combines upload and grading for one-off use.
        This integration needs to recover after either write. Pass{" "}
        <code>grading_request_id</code> through <code>client.request()</code>{" "}
        with <code>auto_evaluate</code> set to false and omit{" "}
        <code>external_ref</code>. Reusing an external reference can replace the
        files of an earlier submission. The learner reference here identifies
        the person, independently of the attempt.
      </aside>

      <h2 id="report">Poll by run ID and inspect the report</h2>
      <p>
        Save this as <code>read_visit.py</code>. Pass the run UUID as the only
        argument. This script only reads records, so it can resume from the same
        ID after a timeout.
      </p>
      <CodeSample label="Python · read_visit.py">{report}</CodeSample>
      <CodeSample label="Bash · Read the result">{`read -rp 'Run UUID: ' RUN_ID
python read_visit.py "$RUN_ID"`}</CodeSample>
      <p>
        Expect the criterion key <code>change</code> and a maximum of five
        points. The answer earns four by the written rule because it omits
        April’s count as the denominator. The offline heuristic cannot read that
        distinction. With only a text excerpt and no measured signals, it gives
        a neutral half-score with low confidence. Treat this as a test of the
        data flow and check the{" "}
        <Link href="/docs/results">evidence and review decision</Link> in the
        console.
      </p>
      <p>
        Both <code>completed</code> and <code>needs_review</code> stop polling.
        A staff key can read an unreleased grade. Check <code>released_at</code>{" "}
        before sharing results with learners. For automatic delivery, use a{" "}
        <Link href="/docs/webhooks">signed release webhook</Link>.
      </p>

      <h2 id="recovery">Recover without creating another attempt</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">What happened</th>
            <th scope="col">What to do next</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Lost response or server error</th>
            <td>
              If you have the run ID, rerun <code>read_visit.py</code>.
              Otherwise rerun <code>submit_visit.py</code> unchanged with the
              same request ID, workspace and key. The server checks the saved
              payload before returning the prior IDs.
            </td>
          </tr>
          <tr>
            <th scope="row">400 or 403</th>
            <td>
              Check the assignment slug, rubric UUID, permissions and panel
              policy. A changed answer needs a fresh request ID. A different
              service key also changes the retry identity.
            </td>
          </tr>
          <tr>
            <th scope="row">429</th>
            <td>
              The SDK retries rate limits and honors a numeric{" "}
              <code>Retry-After</code>. After exhausting retries, wait the
              indicated interval. Check workspace limits or budget if the
              response persists.
            </td>
          </tr>
          <tr>
            <th scope="row">Failed, cancelled or no report</th>
            <td>
              Open the saved ID in <Link href="/runs">Runs</Link> and inspect
              the steps. A missing report can return 404. Fix the cause before
              starting a new run against the saved submission.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        The client backs off on transport failures and server errors for reads.
        It leaves ambiguous POSTs to the caller. When finished, revoke the
        practice key and run <code>unset GRADELLM_API_KEY</code>. Keep reports
        and citations out of shared build logs.
      </p>
    </GuidePage>
  );
}

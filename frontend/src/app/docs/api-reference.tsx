import Link from "./guide-link";
import CodeSample from "./code-sample";

const authenticate = `export GRADELLM_URL='http://localhost:3000'
export GRADELLM_TENANT='your-workspace-slug'
read -rsp 'GradeLLM service key: ' GRADELLM_KEY
echo
export GRADELLM_KEY

curl --fail-with-body -sS "$GRADELLM_URL/api/v1/me/" \\
  -H "Authorization: Bearer $GRADELLM_KEY" \\
  -H "X-Tenant: $GRADELLM_TENANT"`;

const judge = `curl --fail-with-body -sS "$GRADELLM_URL/api/v1/judge/" \\
  -H "Authorization: Bearer $GRADELLM_KEY" \\
  -H "X-Tenant: $GRADELLM_TENANT" \\
  -H "Content-Type: application/json" \\
  --data '{
    "criterion": "Does the function return the sum of both inputs?",
    "text": "def add(a, b):\\n    return a + b",
    "judges": ["or-nemotron-free"],
    "refresh": true,
    "max_score": 10
  }'`;

const directory = `curl --fail-with-body -sS "$GRADELLM_URL/api/v1/assignments/?page_size=50" \\
  -H "Authorization: Bearer $GRADELLM_KEY" \\
  -H "X-Tenant: $GRADELLM_TENANT"`;

const setup = `export GRADELLM_ASSIGNMENT='your-assignment-slug'
export GRADELLM_REQUEST_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
echo "$GRADELLM_REQUEST_ID"`;

const grade = `import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

base = os.environ["GRADELLM_URL"].rstrip("/") + "/api/v1/"
request_id = os.environ["GRADELLM_REQUEST_ID"]
headers = {
    "Authorization": "Bearer " + os.environ["GRADELLM_KEY"],
    "X-Tenant": os.environ["GRADELLM_TENANT"],
    "Content-Type": "application/json",
}

def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urlopen(Request(base + path, data=data, headers=headers), timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise SystemExit(f"HTTP {error.code}: {error.read(2000).decode(errors='replace')}")

saved = call("submissions/", {
    "assignment": os.environ["GRADELLM_ASSIGNMENT"],
    "grading_request_id": request_id,
    "auto_evaluate": False,
    "files": [{"path": "solution.py", "content": "def add(a, b):\\n    return a + b\\n"}],
})
submission_id = saved["submission"]["id"]
print("Submission", submission_id)

started = call("runs/", {
    "submission": submission_id,
    "grading_request_id": request_id,
})
run_id = started["run"]["id"]
print("Run", run_id)

for attempt in range(30):
    run = call(f"runs/{run_id}/")
    if run["status"] in ("failed", "cancelled"):
        raise SystemExit(run.get("error") or run["status"])
    if run["status"] in ("completed", "needs_review"):
        grade = run["grade"]
        print(run["status"], grade["total_points"], "/", grade["max_points"])
        print("Released", grade["released_at"] or "No")
        break
    time.sleep(2)
else:
    print("Still processing. Resume with GET", base + f"runs/{run_id}/")`;

const inspect = `import base64
from pathlib import Path

file = Path("solution.py")
preview = call("inspect/", {
    "files": [{
        "path": file.name,
        "content_base64": base64.b64encode(file.read_bytes()).decode("ascii"),
    }],
})
for item in preview["read"]:
    print(item["path"], item["kind"], item["excerpt_bytes"])
    print(item.get("error"), item.get("warnings"), item["unavailable"])
    print(item["excerpt"])`;

export default function ApiReference() {
  return (
    <>
      <p>
        Use <code>POST /api/v1/judge/</code> for immediate feedback on one
        answer. For a saved grade with tests, evidence and a review history,
        create a submission and start a run. The{" "}
        <Link href="/docs/first-grade">first grade guide</Link> walks through
        the same flow in the console.
      </p>

      <p>
        Sending a project or documents? Follow the{" "}
        <Link href="/docs/multipart">multipart upload guide</Link>. To receive
        grades after release, connect a{" "}
        <Link href="/docs/webhooks">signed webhook</Link>.
      </p>
      <h2 id="authentication">Connect to a workspace</h2>
      <p>
        Issue a service key in{" "}
        <Link href="/settings/access">Settings → Members &amp; API keys</Link>.
        Copy it when it appears. The examples use Bash and the local Compose
        address. Replace the address with your console origin and set the
        workspace slug. Use HTTPS for a remote deployment.
      </p>
      <CodeSample label="Bash · check access">{authenticate}</CodeSample>
      <p>
        Check <code>active_tenant</code> and <code>permissions</code> in the
        response. Each key belongs to one workspace. If supplied,{" "}
        <code>X-Tenant</code> must match its slug. Keep the key in a server-side
        secret store and out of client bundles.
      </p>
      <p>
        Check <code>GET /api/auth/options/</code> for the{" "}
        <Link href="/docs/deployment#access">available sign-in methods</Link>.
        For user sign-in, send <code>username</code> and <code>password</code>{" "}
        as JSON to <code>POST /api/auth/token/</code>. Use the returned{" "}
        <code>access</code> token as the bearer credential. Renew it with{" "}
        <code>POST /api/auth/token/refresh/</code> and the <code>refresh</code>{" "}
        field. Store the replacement refresh token after every renewal. Users
        with multiple workspaces must select one with <code>X-Tenant</code>.
      </p>
      <h3>Choose the permissions for your workflow</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">Task</th>
            <th scope="col">Required permissions</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Inspect files or list judges</td>
            <td>
              <code>rubric.read</code>
            </td>
          </tr>
          <tr>
            <td>Judge one answer</td>
            <td>
              <code>run.execute</code>
            </td>
          </tr>
          <tr>
            <td>Save work and run the retryable Python example</td>
            <td>
              <code>submission.write</code>, <code>submission.read</code>,{" "}
              <code>run.execute</code>, <code>run.read</code>
            </td>
          </tr>
          <tr>
            <td>Read grades and supporting evidence</td>
            <td>
              <code>run.read</code>
            </td>
          </tr>
          <tr>
            <td>Create assignments or rubrics</td>
            <td>
              <code>rubric.write</code>
            </td>
          </tr>
          <tr>
            <td>Start a run with a custom test selection</td>
            <td>
              <code>run.execute</code> and <code>rubric.write</code>
            </td>
          </tr>
          <tr>
            <td>Release or hold grades</td>
            <td>
              <code>run.override</code>
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="judge">Judge a single answer</h2>
      <p>
        Choose a configured model in <Link href="/judges">Judges</Link> or check{" "}
        <code>GET /api/v1/judges/</code>. The example sends a short function to
        OpenRouter. Replace <code>or-nemotron-free</code> with a judge your
        workspace can use. Confirm the model’s price and data policy before
        sending learner work.
      </p>
      <CodeSample label="cURL">{judge}</CodeSample>
      <p>
        Set <code>refresh</code> to <code>true</code> to bypass GradeLLM’s
        response cache. A new call can incur charges. Omit <code>judges</code>{" "}
        to use the workspace’s <code>default_judges</code>. Select each judge
        once and stay within <code>max_panel_size</code>. If every requested
        judge is unavailable, the API returns an error without a score.
      </p>
      <p>
        Read <code>score</code>, <code>max_score</code> and{" "}
        <code>confidence</code>. The <code>verdicts</code> array contains
        individual scores and explanations. Check <code>verdicts[].judge</code>{" "}
        to see who responded. Check <code>from_cache</code> and{" "}
        <code>tokens_used</code> on each verdict. For missing answers, inspect{" "}
        <code>panel.unavailable</code>, <code>panel.failed</code> and{" "}
        <code>panel.refused</code>.
      </p>

      <h2 id="saved-grades">Create a saved grade</h2>
      <p>
        Use this JSON example for a single answer. For binary attachments, see{" "}
        <Link href="/docs/multipart#curl">upload with cURL</Link>.
      </p>
      <p>
        Use a practice assignment with a default rubric. The following script
        saves a real submission and runs the configured judges and tests.
        Workspace policies can automatically release a grade or send a
        notification.
      </p>
      <CodeSample label="cURL · list assignments">{directory}</CodeSample>
      <p>
        Pick an entry in <code>results</code> with a populated{" "}
        <code>default_rubric</code>. Use its <code>slug</code> for the upload.
        Generate one request ID per attempt and keep it for retries.
      </p>
      <CodeSample label="Bash · prepare one attempt">{setup}</CodeSample>
      <CodeSample label="Python 3 · save, start and poll">{grade}</CodeSample>
      <h3>Retry without duplicating work</h3>
      <p>
        A successful upload returns <code>201</code> and{" "}
        <code>submission.id</code>. Setting <code>auto_evaluate</code> to false
        lets you start grading separately. If a response is lost, repeat the
        request with the same credential, body and{" "}
        <code>grading_request_id</code>. Generate a new UUID for changed work.
        The retryable submission endpoint requires{" "}
        <code>auto_evaluate: false</code> and no <code>external_ref</code>.
      </p>
      <p>
        Starting a run returns <code>202</code> and <code>run.id</code>. Use
        that ID for polling even if <code>task_id</code> is empty. A run with{" "}
        <code>awaiting_dispatch</code> is saved and waiting for a worker
        handoff.
      </p>
      <h3>Choose a rubric, judges and tests</h3>
      <p>
        Pass a rubric version UUID in <code>rubric</code> on the run request to
        override the assignment default. With <code>rubric.read</code> and{" "}
        <code>run.execute</code>, query{" "}
        <code>
          GET /api/v1/assignments/{"{id}"}/grading-options/?rubric=
          {"{rubric_id}"}
        </code>{" "}
        for the panel, maximum panel size and test suites. Use the assignment
        UUID here. Send judge names in <code>options.judges</code> and selected
        suite UUIDs in <code>options.test_suite_ids</code>. Omit both to use the
        defaults.
      </p>
      <p>
        Check <code>active_cases</code> and <code>can_score</code> before
        counting a suite toward a grade. See{" "}
        <Link href="/docs/grading">Grading</Link> for criterion weights, test
        evidence and review rules.
      </p>

      <h2 id="files">Inspect an attachment</h2>
      <p>
        Reuse the Python imports and <code>call</code> helper above with a local{" "}
        <code>solution.py</code>. Inspection sends files to the server for
        extraction without calling a judge. It accepts up to eight files. The
        judge endpoint accepts up to eight files totaling 8 MiB.
      </p>
      <CodeSample label="Python 3 · inspect only">{inspect}</CodeSample>
      <p>
        The text preview is capped at 4,000 characters. Review any extraction
        errors, warnings or unavailable checks. An image can yield metadata
        alone. Choose a judge with <code>native_media</code> to assess its
        pixels. See <Link href="/docs/inputs">Files and inputs</Link> for
        supported formats.
      </p>

      <h2 id="results">Read and release results</h2>
      <p>
        In the paths below, replace <code>{"{id}"}</code> with the run UUID.
        Prefix each path with <code>/api/v1/</code>.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Request</th>
            <th scope="col">What to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>
              <code>GET runs/{"{id}"}/</code>
            </td>
            <td>
              Read <code>status</code>, <code>progress</code>,{" "}
              <code>grade</code> and <code>criterion_scores</code> directly from
              the response.
            </td>
          </tr>
          <tr>
            <td>
              <code>GET runs/{"{id}"}/steps/</code>
            </td>
            <td>See which workers ran and where a step failed.</td>
          </tr>
          <tr>
            <td>
              <code>GET runs/{"{id}"}/evidence/?group=tests</code>
            </td>
            <td>
              Read test evidence. Other groups include <code>judgments</code>{" "}
              and <code>agents</code>.
            </td>
          </tr>
          <tr>
            <td>
              <code>GET runs/{"{id}"}/report/</code>
            </td>
            <td>
              Retrieve feedback and individual items when the report is ready.
            </td>
          </tr>
          <tr>
            <td>
              <code>GET review-queue/</code>
            </td>
            <td>
              List up to 200 flagged, unreleased grades ordered by confidence.
            </td>
          </tr>
          <tr>
            <td>
              <code>POST runs/{"{id}"}/release/</code>
            </td>
            <td>
              Publish a reviewed grade. Supply a JSON <code>reason</code> of at
              least eight characters.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Stop polling at <code>completed</code>, <code>needs_review</code>,{" "}
        <code>failed</code> or <code>cancelled</code>. Check{" "}
        <code>grade.released_at</code> before showing scores to learners. A
        completed run can still be awaiting release. Access through{" "}
        <code>run.read_own</code> is limited to the learner’s released runs.
      </p>
      <h3>Page through large directories</h3>
      <p>
        Start with{" "}
        <code>GET /api/v1/learners/?pagination=cursor&amp;page_size=100</code>{" "}
        or use the same query on <code>submissions/</code>. Both require{" "}
        <code>submission.read</code> for workspace-wide access. Request the path
        and query string from each <code>next</code> link at your configured API
        origin until the link is null. Cursor pages use ID order and omit the
        total count. For numbered pages, use{" "}
        <code>page=2&amp;page_size=100</code>.
      </p>

      <h2 id="integrations">Automate imports and delivery</h2>
      <ol>
        <li>
          List connectors and configured connections with{" "}
          <code>GET /api/v1/connectors/</code> and{" "}
          <code>GET /api/v1/connections/</code>. Both require{" "}
          <code>analytics.read</code>.
        </li>
        <li>
          With <code>integration.manage</code>, send a POST to{" "}
          <code>/api/v1/connections/{"{id}"}/test/</code> to check the
          connection. For active sources, POST to{" "}
          <code>/api/v1/connections/{"{id}"}/sync/</code> to queue an import.
        </li>
        <li>
          Subscribe a destination to <code>grade.released</code> for published
          results. Use <code>run.completed</code> for processing status. Set{" "}
          <code>config.delivery_assignments</code> to local assignment UUIDs to
          limit delivery. For general webhooks, an empty list includes all
          assignments.
        </li>
        <li>
          For LTI AGS grade delivery, select exactly one assignment and set{" "}
          <code>config.learner_map</code> to an object mapping local learner
          UUIDs to unique LTI user IDs. For a grade destination with a fixed
          recipient, such as Open edX or Sakai, select one assignment and set{" "}
          <code>config.delivery_learner_id</code> to the local learner UUID.
          Verify the matching external account before releasing a score.
        </li>
        <li>
          Check <code>GET /api/v1/connections/{"{id}"}/activity/</code> for
          recent syncs and deliveries. See{" "}
          <Link href="/docs/integrations">Integrations</Link> for setup.
        </li>
      </ol>
      <p>
        Outgoing webhook requests contain <code>event</code>,{" "}
        <code>sent_at</code> and <code>data</code>. When a signing secret is
        configured, compare the <code>X-GradeLLM-Signature</code> header to{" "}
        <code>sha256=</code> followed by the hexadecimal HMAC-SHA256 of the
        exact request body using that secret.
      </p>

      <h2 id="errors">Handle errors</h2>
      <p>
        Read <code>detail</code> and any field-specific errors before retrying.
      </p>
      <ul>
        <li>
          <code>400</code> Check field names, assignment slug, UUIDs and grading
          options.
        </li>
        <li>
          <code>401</code> Replace an expired or revoked credential. For{" "}
          <code>403</code>, check workspace membership, permissions and spending
          restrictions.
        </li>
        <li>
          <code>404</code> Verify the resource belongs to the workspace. A
          feedback report may still be pending.
        </li>
        <li>
          <code>409</code> Refresh the resource before acting again. The grade
          may already be released.
        </li>
        <li>
          <code>422</code> Inspect <code>blocked</code> and{" "}
          <code>guardrails</code> on a rejected judge request.
        </li>
        <li>
          <code>429</code> Respect <code>Retry-After</code> when present. If a
          budget was exceeded, check the workspace limit before retrying.
        </li>
        <li>
          <code>503</code> Check unavailable, failed or refused judges when the
          panel returned no verdict.
        </li>
      </ul>

      <h2 id="architecture">Architecture and API tools</h2>
      <p>
        The console proxies <code>/api/</code> requests to Django. Django stores
        the submission and run in the database. Celery workers process queued
        runs and save evidence, scores and feedback. If work stays pending,
        check the worker logs and broker status at{" "}
        <code>GET /api/v1/health/</code>. The readiness endpoint checks the
        database and cache. See <Link href="/docs/deployment">Deployment</Link>{" "}
        for service configuration.
      </p>
      <p>
        <Link href="/api/schema/" target="_blank" rel="noopener noreferrer">
          OpenAPI schema
        </Link>
        {" · "}
        <Link href="/api/docs/" target="_blank" rel="noopener noreferrer">
          Swagger UI
        </Link>
        {" · "}
        <Link href="/api/redoc/" target="_blank" rel="noopener noreferrer">
          ReDoc
        </Link>
      </p>
    </>
  );
}

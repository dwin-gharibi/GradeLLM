import CodeSample from "./code-sample";
import Link from "./guide-link";

const connection = String.raw`export GRADELLM_URL='http://localhost:3000'
export GRADELLM_TENANT='your-workspace-slug'
export GRADELLM_ASSIGNMENT='your-assignment-slug'
read -rsp 'GradeLLM service key: ' GRADELLM_KEY
echo
export GRADELLM_KEY
export GRADELLM_REQUEST_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
echo "$GRADELLM_REQUEST_ID"`;

const files = String.raw`printf 'def add(a, b):\n    return a + b\n' > solution.py
printf 'from solution import add\n\ndef test_negative():\n    assert add(-3, 1) == -2\n' > test_solution.py`;

const upload = String.raw`curl --fail-with-body -sS "$GRADELLM_URL/api/v1/submissions/" \
  -H "Authorization: Bearer $GRADELLM_KEY" \
  -H "X-Tenant: $GRADELLM_TENANT" \
  -F "assignment=$GRADELLM_ASSIGNMENT" \
  -F 'auto_evaluate=false' \
  -F "grading_request_id=$GRADELLM_REQUEST_ID" \
  -F 'files=@solution.py;type=text/x-python' \
  -F 'files=@test_solution.py;type=text/x-python' \
  --form-string 'inline_files=[{"path":"notes/design.md","content":"Check negative sums."}]' \
  --form-string 'metadata={"exercise":"addition"}' \
  -o receipt.json -w 'HTTP %{http_code}\n'`;

const receipt = String.raw`python3 - <<'PY'
import json
with open("receipt.json") as f:
    receipt = json.load(f)
if "submission" not in receipt:
    raise SystemExit(receipt)
saved = receipt["submission"]
print("Submission", saved["id"])
print("Attempt", saved["attempt"])
print("Files", sorted(asset["path"] for asset in saved["assets"]))
PY`;

const python = String.raw`import json
import os
import requests

env = os.environ
data = {
    "assignment": env["GRADELLM_ASSIGNMENT"],
    "auto_evaluate": "false",
    "grading_request_id": env["GRADELLM_REQUEST_ID"],
    "inline_files": json.dumps([
        {"path": "notes/design.md", "content": "Check negative sums."}
    ]),
    "metadata": json.dumps({"exercise": "addition"}),
}
with open("solution.py", "rb") as solution, open("test_solution.py", "rb") as tests:
    response = requests.post(
        env["GRADELLM_URL"].rstrip("/") + "/api/v1/submissions/",
        headers={
            "Authorization": "Bearer " + env["GRADELLM_KEY"],
            "X-Tenant": env["GRADELLM_TENANT"],
        },
        data=data,
        files=[
            ("files", ("solution.py", solution, "text/x-python")),
            ("files", ("test_solution.py", tests, "text/x-python")),
        ],
        timeout=30,
        allow_redirects=False,
    )
if response.status_code != 201:
    raise SystemExit(f"Upload failed (HTTP {response.status_code})")
saved = response.json()["submission"]
print("Submission", saved["id"])
print("Attempt", saved["attempt"])
print("Files", sorted(asset["path"] for asset in saved["assets"]))`;

const grade = String.raw`import os
import requests

env = os.environ
base = env["GRADELLM_URL"].rstrip("/") + "/api/v1/runs/"
headers = {
    "Authorization": "Bearer " + env["GRADELLM_KEY"],
    "X-Tenant": env["GRADELLM_TENANT"],
}
response = requests.post(
    base,
    headers=headers,
    json={
        "submission": input("Submission ID: ").strip(),
        "reviewed_attempt": int(input("Attempt number: ")),
        "grading_request_id": env["GRADELLM_REQUEST_ID"],
    },
    timeout=30,
    allow_redirects=False,
)
response.raise_for_status()
run_id = response.json()["run"]["id"]
print("Check status with GET", base + run_id + "/")`;

export default function MultipartGuide() {
  return (
    <>
      <p>
        Use <code>POST /api/v1/submissions/</code> with{" "}
        <code>multipart/form-data</code> to save several files as one attempt.
        We’ll send a Python solution, a test and a short design note, then check
        the receipt before starting a grading run.
      </p>
      <aside>
        <strong>Choose the right endpoint</strong>
        <p>
          For a text-only request, send{" "}
          <Link href="/docs/api#saved-grades">JSON with a files array</Link>. To
          check what a judge can read without saving an attempt, use{" "}
          <Link href="/docs/api#files">file inspection</Link>. The inspection
          and quick judgment endpoints use JSON attachments.
        </p>
      </aside>
      <h2 id="prepare">Prepare the assignment and files</h2>
      <ol>
        <li>
          Use a practice workspace. Create the{" "}
          <Link href="/docs/first-grade">integer exercise</Link> or choose an
          existing assignment with a default rubric. Copy its slug from{" "}
          <code>GET /api/v1/assignments/</code>.
        </li>
        <li>
          Follow <Link href="/docs/api#authentication">service key setup</Link>.
          Grant <code>submission.write</code>, <code>submission.read</code>,{" "}
          <code>run.execute</code> and <code>run.read</code> before uploading.
          The examples use <code>grading_request_id</code> to make retries safe,
          so the API checks all four permissions on the first upload. Keep the
          key on your server.
        </li>
        <li>
          Open Bash in a new, private directory outside your repository. Keep
          the scripts and <code>receipt.json</code> together. Replace both slugs
          below and run the setup once. Save the printed request ID to recover
          from a lost response.
        </li>
      </ol>
      <p>
        For an upload-only service with <code>submission.write</code>, omit{" "}
        <code>grading_request_id</code> and keep{" "}
        <code>auto_evaluate=false</code>. Send the files once. Repeating that
        request can create a new attempt.
      </p>
      <CodeSample label="Bash · connection">{connection}</CodeSample>
      <p>
        These commands create two small files in the current directory. The
        third file will travel as inline text.
      </p>
      <CodeSample label="Bash · example files">{files}</CodeSample>
      <h2 id="curl">Upload with cURL</h2>
      <p>
        Repeat the <code>files</code> field for each attachment. The{" "}
        <code>@</code> tells cURL to read bytes from disk. Let cURL generate the
        Content-Type header with its multipart boundary.
      </p>
      <CodeSample label="cURL · upload">{upload}</CodeSample>
      <p>
        Expect HTTP 201. The response is in <code>receipt.json</code>, including
        validation details if the server rejected the request.
      </p>
      <CodeSample label="Bash · read receipt">{receipt}</CodeSample>
      <p>
        Keep the submission UUID and attempt number together. Check all three
        paths below. The request ID identifies your original operation.
      </p>
      <CodeSample label="Expected paths">
        {"['notes/design.md', 'solution.py', 'test_solution.py']"}
      </CodeSample>
      <h2 id="python">Send the same files with Python</h2>
      <p>
        Use Python 3 with <code>requests</code> installed in your project. Save
        this as <code>upload.py</code> and run <code>python3 upload.py</code> in
        the same shell. A list of pairs preserves both <code>files</code>{" "}
        entries. A dictionary with duplicate keys would drop one.
      </p>
      <CodeSample label="Python · upload.py">{python}</CodeSample>
      <aside>
        <strong>Check the retry</strong>
        <p>
          If you ran both examples with the same setup, compare the submission
          IDs. They should match. A second 201 with the same ID means GradeLLM
          returned your original attempt. Change a file and repeat with the same
          request ID to see HTTP 400. Use a new request ID only when you intend
          to save new work.
        </p>
      </aside>
      <h2 id="fields">Choose form fields for your application</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">What to send</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>assignment</code>
            </th>
            <td>
              Required assignment slug in the workspace named by{" "}
              <code>X-Tenant</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>files</code>
            </th>
            <td>
              One binary part per file. Use the exact field name{" "}
              <code>files</code> each time. Include the filename and extension,
              for example <code>report.pdf</code> or <code>diagram.png</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>inline_files</code>
            </th>
            <td>
              Optional JSON array sent as a text field alongside an upload. Each
              item needs a relative <code>path</code> and either UTF-8{" "}
              <code>content</code> or <code>content_base64</code>. Use a JSON
              request with <code>files</code> when all items are inline.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>metadata</code>
            </th>
            <td>
              Optional JSON object encoded once as text. Keep client references
              here. GradeLLM reserves <code>grade_request_key</code> and{" "}
              <code>grade_request_hash</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>learner_name</code>, <code>learner_email</code>
            </th>
            <td>
              Staff can associate work with a learner. A signed-in learner
              submits under their own account. An email alone does not grant
              access to the grade.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>source</code>, <code>external_learner_id</code>
            </th>
            <td>
              For imports, pair a stable source with the learner’s identifier in
              that system. The default source is <code>upload</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>grading_request_id</code>
            </th>
            <td>
              Optional UUID for retrying an upload. Set{" "}
              <code>auto_evaluate=false</code> and omit{" "}
              <code>external_ref</code>. Keep the same credentials, workspace,
              assignment, learner fields, source, metadata, filenames, bytes and
              order on a retry.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>auto_evaluate</code>, <code>rubric_slug</code>
            </th>
            <td>
              Automatic grading defaults to true. Omit the request ID in this
              mode. Specify a rubric slug to use its latest version or let the
              assignment choose.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Use <code>external_ref</code> only for an integration that intends to
        replace ungraded work and increment its attempt number. Once a run
        exists, new work gets a separate submission ID. Keep the reference
        unique across learners in the assignment.
      </p>
      <h2 id="grade">Grade the saved attempt</h2>
      <p>
        Confirm the saved paths first. An uploaded test belongs to the student’s
        submission. Configure the{" "}
        <Link href="/docs/grading">instructor tests and rubric</Link>{" "}
        separately. Save the following as <code>grade.py</code> and run{" "}
        <code>python3 grade.py</code>. Enter the submission UUID and attempt
        number printed on the receipt. Use the same service key and request ID
        as the upload.
      </p>
      <CodeSample label="Python · grade.py">{grade}</CodeSample>
      <p>
        An integration can replace files under the same submission ID. Sending{" "}
        <code>reviewed_attempt</code> prevents grading a replacement by mistake.
        If a newer attempt arrives, open the submission and check the new files
        before using its attempt number.
      </p>
      <aside>
        <strong>Keep the reviewed rubric in sync.</strong> Before uploading,
        fetch{" "}
        <code>
          GET /api/v1/assignments/{"{id}"}/grading-options/?rubric=
          {"{rubric_id}"}
        </code>{" "}
        with <code>rubric.read</code> and <code>run.execute</code>. Send the
        returned <code>brief_revision</code> as <code>reviewed_brief</code>{" "}
        alongside the <code>rubric</code> UUID when starting the run. If the
        question or rubric changed, review the new version and retry with its
        revision and the saved submission ID. The worker checks again before
        grading. If the brief changed in the queue, the run fails without a
        grade. Review the changes and start a new run with a fresh request ID.
      </aside>
      <p>
        <Link href="/docs/api#results">Check the run</Link> at the printed URL
        using the same authentication headers. Retrying the run request with the
        same IDs returns the same run. A score marked <code>needs_review</code>{" "}
        requires an instructor’s attention. Check <code>grade.released_at</code>{" "}
        before sharing results or{" "}
        <Link href="/docs/webhooks">sending notifications</Link>.
      </p>
      <h2 id="errors">Recover from a failed upload</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">What happened</th>
            <th scope="col">Next step</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">400 or missing files</th>
            <td>
              Check the exact field name, boundary, assignment slug and JSON
              encoding. Use <code>files</code> instead of <code>files[]</code>.
              Compare the receipt with your manifest before grading.
            </td>
          </tr>
          <tr>
            <th scope="row">401 or 403</th>
            <td>
              Verify the token and tenant at <code>GET /api/v1/me/</code> and
              check all four scopes if you sent <code>grading_request_id</code>{" "}
              with the upload.
            </td>
          </tr>
          <tr>
            <th scope="row">409 or 429</th>
            <td>
              Check the assignment’s attempt policy. For throttled requests,
              wait for the interval in <code>Retry-After</code> if present.
            </td>
          </tr>
          <tr>
            <th scope="row">413 or incomplete receipt</th>
            <td>
              Check request limits on the proxy and application. Oversized
              assets and ignored paths such as <code>node_modules/</code> can be
              skipped. For ZIP uploads compare the unpacked paths as well.
            </td>
          </tr>
          <tr>
            <th scope="row">Timeout</th>
            <td>
              Retry the same payload with the original request ID. For an
              unkeyed request, check Submissions first to avoid recording a
              second attempt.
            </td>
          </tr>
          <tr>
            <th scope="row">201 without a score</th>
            <td>
              With automatic grading off, start the run above. Otherwise check{" "}
              <code>evaluation.run_id</code>, <code>awaiting_dispatch</code> and{" "}
              <code>reason</code>.{" "}
              <Link href="/docs/troubleshooting#queue">
                Diagnose a queued run
              </Link>{" "}
              before resubmitting.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Default ingestion limits are 256 MiB per asset, 2,000 files and 2 GiB of
        expanded archive data. Operators can adjust{" "}
        <code>GRADELLM_MAX_ASSET_BYTES</code>, <code>GRADELLM_MAX_ASSETS</code>{" "}
        and <code>GRADELLM_MAX_EXPANDED_BYTES</code>. HTTP and framework limits
        can be lower. Keep batches small because the API reads uploaded bytes
        into memory.
      </p>
      <p>
        After checking the run, clear the key with{" "}
        <code>unset GRADELLM_KEY</code> and revoke the practice key. Remove the
        temporary files when you no longer need the receipt.
      </p>
    </>
  );
}

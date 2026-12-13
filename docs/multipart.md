# Upload a solution with supporting files

Send two Python files and a design note as **one attempt**. Verify the saved paths, repeat the request safely, then use the receipt to start grading.

[Browser guide](http://localhost:3000/docs/multipart) · [API reference](platform.md#api) · [Practice assignment](first-evaluation.md) · [Signed webhooks](http://localhost:3000/docs/webhooks)

[![The multipart guide opens with a choice of endpoints and instructions for preparing the assignment.](assets/screenshots/multipart.jpg)](http://localhost:3000/docs/multipart)

## 1. Choose how to send the work

| Task | Request |
| --- | --- |
| Save files from disk together with a note | `POST /api/v1/submissions/` with `multipart/form-data` |
| Save generated text or base64 data only | Same endpoint with a [JSON files array](http://localhost:3000/docs/api#saved-grades) |
| Preview text extraction without recording an attempt | [Inspect attachments](http://localhost:3000/docs/api#files) using JSON |
| Ask one question about an answer | [Quick judgment](http://localhost:3000/docs/api#judge) using JSON |
| Re-evaluate an existing attempt | [Start a run](#5-grade-the-saved-attempt) with the saved submission ID |

A PDF and an image can travel in the same request. File storage, text extraction and visual assessment are separate steps. Check [supported inputs](http://localhost:3000/docs/inputs) before deciding which judge should evaluate an attachment.

## 2. Prepare a practice assignment

Create the [integer exercise](first-evaluation.md) or choose a practice assignment with a default rubric. Create a service key under **Members & API keys**. Keep it on your server. Use HTTPS outside the local preview.

Start a private Bash session with Python 3 and cURL. Work in a new directory so the examples cannot overwrite another solution. The upload writes a private `receipt.json`. Keep it with the scripts until you have verified the run.

```bash
workdir="$(mktemp -d)" && cd "$workdir" && pwd
```

Check that the command printed a new directory before continuing. Run the rest of the exercise in this shell.

**Grant all four scopes before the first upload.** The examples send `grading_request_id` to make retries safe, even though grading starts separately.

| Operation | Scope |
| --- | --- |
| List assignments | `submission.write` or `rubric.read` |
| Upload with `grading_request_id` (steps 3 and 4) | `submission.write`, `submission.read`, `run.execute`, `run.read` |
| Start a run with `grading_request_id` (step 5) | `submission.read`, `run.execute`, `run.read` |
| Monitor the saved run | `run.read` |

For an upload-only service with `submission.write`, omit `grading_request_id` and keep `auto_evaluate=false`. Send the files once and skip the replay and grading steps. A second upload can create another attempt.

Replace both slugs. Find the assignment slug in the response to `GET /api/v1/assignments/`. Run this setup **once per intended attempt**. Save the printed request UUID with the upload in your application before making the first call.

```bash
export GRADELLM_URL='http://localhost:3000'
export GRADELLM_TENANT='your-workspace-slug'
export GRADELLM_ASSIGNMENT='your-assignment-slug'
read -rsp 'GradeLLM service key: ' GRADELLM_KEY
echo
export GRADELLM_KEY
export GRADELLM_REQUEST_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
echo "$GRADELLM_REQUEST_ID"
```

These commands write two files in the current directory. The third file travels inside the form as text.

```bash
printf 'def add(a, b):\n    return a + b\n' > solution.py
printf 'from solution import add\n\ndef test_negative():\n    assert add(-3, 1) == -2\n' > test_solution.py
```

## 3. Upload with cURL

The field name is exactly `files`. Repeat it for each attachment, using `@` before a filename to send its bytes. Let cURL generate the Content-Type header and boundary. Keep the trailing slash in the URL.

```bash
curl --fail-with-body -sS "$GRADELLM_URL/api/v1/submissions/" \
  -H "Authorization: Bearer $GRADELLM_KEY" \
  -H "X-Tenant: $GRADELLM_TENANT" \
  -F "assignment=$GRADELLM_ASSIGNMENT" \
  -F 'auto_evaluate=false' \
  -F "grading_request_id=$GRADELLM_REQUEST_ID" \
  -F 'files=@solution.py;type=text/x-python' \
  -F 'files=@test_solution.py;type=text/x-python' \
  --form-string 'inline_files=[{"path":"notes/design.md","content":"Check negative sums."}]' \
  --form-string 'metadata={"exercise":"addition"}' \
  -o receipt.json -w 'HTTP %{http_code}\n'
```

Expect HTTP 201. Read the receipt before you grade.

```bash
python3 - <<'PY'
import json
with open("receipt.json") as f:
    receipt = json.load(f)
if "submission" not in receipt:
    raise SystemExit(receipt)
saved = receipt["submission"]
print("Submission", saved["id"])
print("Attempt", saved["attempt"])
print("Files", sorted(asset["path"] for asset in saved["assets"]))
PY
```

The submission ID is a UUID assigned by the server. The sorted paths should be `notes/design.md`, `solution.py` and `test_solution.py`. Store this ID alongside the request UUID. Treat the full receipt as private.

## 4. Try a safe replay with Python

Use Python with the `requests` package installed. Save the example as `upload.py`, then run `python3 upload.py` in the same shell. The list of file pairs preserves both attachments.

```python
import json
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
print("Files", sorted(asset["path"] for asset in saved["assets"]))
```

**Checkpoint.** Compare the submission IDs printed by cURL and Python. Both clients should receive HTTP 201 and the same ID. Change the contents of `solution.py` and run the script again with the original request ID. Expect HTTP 400 because the saved solution differs. The original submission remains intact.

| Field | Contract |
| --- | --- |
| `assignment` | Required slug in the workspace identified by `X-Tenant`. |
| `files` | One part per file. Send the original filename and extension. Use a ZIP for a directory tree. |
| `inline_files` | JSON array encoded once as text alongside a file part. Each entry needs a relative `path` and either `content` or `content_base64`. |
| `metadata` | A JSON object encoded once as text. The service reserves `grade_request_key` and `grade_request_hash`. |
| `learner_name`, `learner_email` | Staff may associate the attempt with a learner. Signed-in learners submit under their own identity. An email alone grants no account access. |
| `source`, `external_learner_id` | Supply both when matching learners by an external system’s identifier. |
| `grading_request_id` | Client-generated UUID for a safe retry. Use `auto_evaluate=false` and omit `external_ref`. |
| `auto_evaluate`, `rubric_slug` | Automatic grading defaults to true. Omit the request ID in that mode. A rubric slug selects its latest version. |

For a retry, keep the credential, workspace, assignment, learner fields, source, metadata, paths, bytes and order unchanged. Use a fresh UUID for a new attempt. For an intentional replacement, `external_ref` matches by workspace, assignment, source and reference. Until grading starts, a replacement can reuse the same submission ID and increment the attempt number. Once a run exists, a replacement gets its own submission ID. Keep references unique across the class.

## 5. Grade the saved attempt

Send the `attempt` number from the receipt you reviewed as `reviewed_attempt`. If the API rejects a newer attempt, reopen the submission and review the replacement files before sending its new number.

To keep the question and rubric consistent during an upload, fetch `GET /api/v1/assignments/{assignment_id}/grading-options/?rubric={rubric_id}` before uploading. This requires `rubric.read` and `run.execute`. Save the response’s `brief_revision` alongside the submission. Include it as `reviewed_brief` with the same `rubric` UUID in your run request. If the server reports a change, review the revised instructions and scoring criteria, then retry with the current revision and the saved submission ID. No second upload is needed.

The worker checks the reviewed revision again before it runs. If it changed while queued, the run fails without releasing a grade. Review the new question and rubric, then start a new run with a fresh request UUID.

An uploaded test belongs to the learner’s submission. Set up [instructor tests and scoring rules](http://localhost:3000/docs/grading) separately. Use the submission ID and attempt printed in step 3, the original service key and the same request UUID. Save this as `grade.py` and run `python3 grade.py` in the original shell.

```python
import os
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
print("Check status with GET", base + run_id + "/")
```

Repeat the command with both IDs unchanged and compare the URLs. The same run should be returned. Use the original authorization and tenant headers to poll the printed URL. The [saved grades example](http://localhost:3000/docs/api#saved-grades) includes a bounded polling loop.

- **completed** means grading finished. Check `grade.released_at` before showing a score.
- **needs_review** calls for [instructor review](http://localhost:3000/docs/results). Keep the result private until release.
- **failed** or **cancelled** means processing stopped. Investigate the recorded run before starting another one.

After the final check, run `unset GRADELLM_KEY` and revoke the practice key. Remove the temporary directory when you no longer need its files.

For an application that publishes results to learners, [verify a signed release event](http://localhost:3000/docs/webhooks#verification) and check current access and release status.

## 6. Recover a failed request

| Symptom | First check |
| --- | --- |
| HTTP 400 | Read the error in `receipt.json`. Check for `files[]`, invalid JSON, an incorrect slug or an altered replay. |
| HTTP 401 or 403 | Check the tenant and credential at `GET /api/v1/me/`, then confirm scopes. |
| HTTP 409 or 429 | Check learner attempt limits. Honor `Retry-After` when present. |
| HTTP 413 | Check the proxy body limit and application request limits before retrying. |
| HTTP 201 with missing files | Compare the saved paths with your manifest. Ignored directories and oversized entries may be skipped. ZIPs can include the archive itself and unpacked files. |
| HTTP 201 without a run | With automatic grading off, use step 5. Otherwise inspect `evaluation.run_id`, `evaluation.awaiting_dispatch` and `evaluation.reason`. Check the grading permission, rubric and budget. |
| Response lost or timed out | Replay the same keyed request. For an unkeyed upload check **Submissions** before retrying. |

The default ingestion limits are 256 MiB per asset (`GRADELLM_MAX_ASSET_BYTES`), 2,000 files (`GRADELLM_MAX_ASSETS`) and 2 GiB of expanded archive data (`GRADELLM_MAX_EXPANDED_BYTES`). The application checks the file count before and after expansion. HTTP and framework limits can be lower. The API reads uploaded files into memory, so keep each request small.

[Diagnose pending runs](http://localhost:3000/docs/troubleshooting#queue) · [Check a Docker preview](preview.md) · [Inspect delivery history](integrations.md)

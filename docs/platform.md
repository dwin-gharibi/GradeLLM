# GradeLLM platform reference

A submission stores a learner’s work. A run evaluates it with one rubric or
pipeline version. The grade records the score and its release time.

[First evaluation](first-evaluation.md) · [System diagram](assets/diagrams/grade-system.svg) · [Request and worker flow](system-design.md) · [Configuration](configuration.md)

## Grading and evidence

In **Grade work**, choose an assignment, add the solution and select a
rubric, judges and tests. **Existing submission** keeps the original attempt
and files when you need a second evaluation. For a quick assessment of one
criterion, use **Judge anything**. It returns a verdict without creating a
submission or a saved grade.

| Stage | What GradeLLM records | Where to look |
| --- | --- | --- |
| Ingestion | Assignment, learner, original files and content hashes | **Submissions** |
| Detection | File signatures, extensions, content and patterns across the bundle | Submission assets |
| Planning | Dependencies, rubric fingerprint, options, registered versions and seed | Run manifest and plan |
| Execution | Step status, cached results, observations and errors | **Tests**, **Agents** and **Evidence timeline** |
| Scoring | Source weights, points, adjustments, confidence and reasons for review | **Breakdown** and **Judge arena** |
| Publication | Grade, feedback, release time and reviewer actions | **Feedback**, **Review queue** and **Audit** |

The [evaluation graph](../backend/gradellm/evaluation/graph.py) orders steps by dependency.
Workers can reuse eligible cached evidence. Check step records for skipped
checks or worker errors. Replaying a run can produce different model answers.

### Rubric scores and confidence

The [aggregator](../backend/gradellm/scoring/aggregator.py) groups evidence
by criterion and source, computes ratios and normalizes weights across
sources that contributed a score. A 20-point criterion with a 60% judge
weight and a 40% execution weight earns 17 points for a 75% judge score
and passing tests. If tests supply no score, the judge alone yields 15
points before adjustments. Missing required evidence can also trigger review.

Confidence accounts for evidence coverage, volume, determinism, judge
agreement and errors. Check individual verdicts before interpreting agreement.
One responding judge gives no comparison. Instructor overrides can update
[reliability estimates](../backend/gradellm/scoring/calibration.py) for a
judge and criterion. Record the evidence behind each correction.

A [grading pipeline](grading-pipelines.md) lets independent graders work in
parallel within a stage. Later stages can use previous scores. A missing or
blocked verdict stops downstream grading and leaves the failed run without
a partial grade. Compare versions against [instructor scores](grading-pipelines.md#compare-with-instructor-scores)
before choosing a version for a course.

### Tests and agent tools

- `sandbox.tests` runs recognized tests that came with the submission.
- `tests.defined` runs instructor cases linked to an assignment or rubric.
  Cases can check exit codes, exact or partial output, regular expressions,
  parsed JSON and generated files. Set points, visibility and blocking
  behavior per case. Link the suite to a criterion with execution weight
  if its result should contribute to that score.
- Guided runs record the selected suites and their fingerprints. A changed
  or unavailable suite can place the grade on hold. Check **Tests** for
  failures, missing results and blocking cases before requeuing.
- In **Grader agents**, review the instructions, tool grants and step limits.
  A reviewer can use `read_evidence`, `read_criterion`, `list_assets` and
  `inspect_asset` to examine existing findings. Execution tools such as
  `run_tests` require a compatible sandbox.

Use [Skill Lab](extensions.md#try-an-inspection) to preview inspections without a model call.
In the Plugin Library, review [extension permissions](extensions.md#organization-permissions)
before sharing checklists, combined inspections or trusted read-only MCP tools.

### Review and release

1. In **Review queue**, open the held run and read the reasons. Compare
   the criterion’s test results, judge reasoning and original file.
2. Use **Re-judge** to request new verdicts or **Requeue** for a new run.
   Use **Override** when you can establish the correct score. Supply a reason.
3. Check **Red flags** for unresolved findings. Token similarity, matching
   images and authorship signals need human interpretation. Exclude shared
   templates and starter files before deciding whether to uphold a flag.
4. Review the learner’s feedback and citations. Release the grade with a
   reason when it is ready. Automatic release also depends on workspace
   and assignment policies. Check `grade.released_at` before sharing scores.

**Compare** shows changes in scores, settings and evidence across two runs.
**Learners** groups attempts and progress by criterion. **Scoreboards** use
released results and support names, handles or positions only. Review audience
settings, freeze time and participant links before sharing. Placing a grade
back on hold cannot recall results already sent to another system.

## Model gateway

The offline heuristic uses measured signals and excerpts. For external judges,
check deployments, credentials and spending in **Model gateway**. A panel
combines independent verdicts. A model group routes each request to one of
several deployments. A fallback deployment adds no extra vote.

[Gateway configuration](../backend/gradellm/gateway/config.py) reads
`GRADELLM["MODEL_GROUPS"]`, `MODEL_ALIASES` and `GATEWAY` from Django
settings and applies workspace overrides. Each deployment specifies a name,
provider and model. Set `api_key_env` to the environment variable containing
the provider key. Built-in transports include Anthropic, OpenRouter and
LiteLLM. Routing strategies include `first-available`, `weighted`,
`round-robin`, `least-latency` and `least-cost`.

| Condition | How the [router](../backend/gradellm/gateway/router.py) responds |
| --- | --- |
| Missing credential | Excludes the deployment from eligible candidates. |
| Rate limit or temporary failure | Applies retry limits, backoff and the request deadline. Repeated failures can trigger cooldown. |
| Context limit | Considers remaining deployments with a larger configured context window. |
| Authentication failure | Quarantines the affected deployment. |
| Provider content refusal | Stops routing that request and reports the refusal. |

Gateway service keys can limit model groups, spending, requests per minute
and tokens per minute. Workspace API keys control access to GradeLLM
endpoints. Keep provider credentials on the server. Check the ledger for
the model, token usage and recorded cost. Reconcile charges with the provider
and allow for concurrent calls when setting budgets.

A completion cache can reuse matching model responses within a workspace.
Inspect cached verdicts, unavailable judges and guardrail findings when a
panel produces fewer fresh responses than expected. External providers may
receive excerpts or media. Review data-sharing rules before enabling them.

### Verify an online result

Select an available online judge under **Judge anything** and check **Request a fresh verdict**. The equivalent API option is `"refresh": true` on `POST /api/v1/judge/`. The response lists each requested judge under `panel.used`, `panel.unavailable`, `panel.refused` or `panel.failed`. Check the verdict’s model, `from_cache` and `tokens_used` before relying on a fresh call.

For a saved question, **Include test results in the score** controls how much of the grade comes from execution. Leave it off for a written answer. For code, set the percentage and attach a scoring suite to the same criterion. A missing judge or incomplete panel can hold a saved grade for review. Retry the affected criterion in **Grading runs** after fixing the provider. Rejudging and correcting a released score both withdraw the report until you release it again. Already downloaded copies remain with the recipient.

## Multilingual text and media

[Text processing](../backend/gradellm/i18n/text.py) normalizes Arabic and
Persian letter variants such as `ي` and `ی` or `ك` and `ک` for comparison.
The tokenizer keeps the zero-width non-joiner inside words such as `می‌رود`.
Text profiles use a 25% right-to-left letter threshold to handle technical
prose mixed with Latin identifiers. Persian and Arabic readability estimates
use word and sentence lengths. Treat these heuristics as review aids.

Check **Capabilities** for installed [media providers](../backend/gradellm/media/providers/).
Options include Tesseract for print, vision OCR for handwriting, Whisper or
Vosk for transcription and Piper or espeak for speech synthesis. Availability
depends on installed tools, language data, models and credentials.

In **Judge anything**, choose the evidence the criterion needs.

| Evidence | How to check it |
| --- | --- |
| Printed words or numbers | Choose **Text only (OCR)**, select **OCR language** and use **Inspect files**. Verify digits and units before grading. The API runs Tesseract locally and sends the extracted words to the judge without image pixels. This works with the offline heuristic. |
| A drawing, color or layout | Choose **Image pixels** and a judge that accepts images. File dimensions in the inspection preview cannot establish what the image shows. |
| A spoken answer | Choose **Full recording** and a judge that accepts audio. For mixed inputs, check every required kind under `native_media_kinds` in `GET /api/v1/judges/`. Image OCR leaves audio requirements unchanged. |

Both `POST /api/v1/inspect/` and `POST /api/v1/judge/` accept
`image_mode: "ocr"` on still images. Set `ocr_language` to `eng` (default),
`fas`, `ara`, `eng+fas` or `eng+ara`. Install the matching Tesseract language
packs on the API server. Check each image’s `read` entry for `media_mode: "ocr"`
and `ocr_language`. If extraction fails, crop the scan or paste the text.
The default `image_mode` is `native`.

For saved rubric runs, [enable media for the agent team](interactive-testing.md#verify-an-image-and-a-spoken-answer)
separately. The quick judgment settings do not carry into an assignment.

## API

[Interactive API guide](http://localhost:3000/docs/api) · [Multipart uploads](multipart.md) · [Signed webhooks](http://localhost:3000/docs/webhooks) · [Registration and sign-in](preview.md#registration-and-sign-in)

![API reference with a saved grading example and copyable Python and shell commands.](assets/screenshots/api-reference.jpg)

Send `Authorization: Bearer <token>` with a workspace service key or user
access token. Select the workspace with `X-Tenant: <slug>` for multi-workspace
accounts. A service key is bound to one workspace. Verify the active workspace
and permissions with `GET /api/v1/me/`. The [API routes](../backend/gradellm/api/urls.py)
below use the `/api/v1/` prefix. Substitute a UUID for `{id}`.

| Request | Purpose |
| --- | --- |
| `GET capabilities/`, `judges/`, `tools/` or `skills/` | Inspect installed capabilities and available judges. |
| `POST inspect/` | Read supported files without asking a judge. Requires `rubric.read`. |
| `POST judge/` | Score text or attachments against one criterion. Requires `run.execute`. |
| `GET test-catalogue/` | List supported test expectations. |
| `GET` or `POST test-suites/` | List or define instructor suites. |
| `GET test-suites/{id}/plan/` | Inspect the commands a suite will run. |
| `POST submissions/` | Upload files and optionally request grading. |
| `POST runs/` | Evaluate a saved submission with a rubric or pipeline version. |
| `GET runs/{id}/` | Poll status and retrieve the grade and criterion scores. |
| `GET runs/{id}/plan/` or `GET runs/{id}/steps/` | Inspect dependencies or step execution. |
| `GET runs/{id}/evidence/` | Filter by `group=tests`, `judgments` or `agents` and optional criterion key. |
| `GET runs/{id}/timeline/` | Read observations in order. |
| `GET runs/{id}/judge-arena/` | Compare judge scores by criterion. |
| `GET runs/{id}/report/` | Retrieve feedback and citations. |
| `GET review-queue/` | Find held grades in ascending confidence order. |
| `POST runs/{id}/override/`, `runs/{id}/hold/` or `runs/{id}/release/` | Record an instructor decision. |
| `POST runs/{id}/replay/` | Request another evaluation linked to an earlier run. |

For separate upload and grading, set `auto_evaluate` to false, save
`submission.id` and send that ID as `submission` to `POST runs/`. Keep
`run.id` for polling. With automatic evaluation, check `evaluation.run_id`
or `evaluation.reason` even after a successful upload. For large directory
reads, follow [cursor links](capacity.md#directory-pagination).

OpenAPI is available at `/api/schema/`, Swagger UI at `/api/docs/` and ReDoc at `/api/redoc/`.

## Python SDK and CLI

Install the [client](../sdk/python/README.md) from the checkout with
`python -m pip install './sdk/python[cli]'` in a Python 3.10+ environment.
Set `GRADELLM_URL` to the server origin, `GRADELLM_TENANT` to the workspace
slug and `GRADELLM_API_KEY` through your secret store. The client adds
`/api/v1/`. The examples need `rubric.read`, `submission.write`, `run.execute`
and `run.read`. Replace `integer-sums` with a practice assignment slug.
Choose one with a default rubric and check release and delivery settings first.

```bash
gradellm capabilities
gradellm judges
gradellm inspect solution.py
gradellm grade solution.py --assignment integer-sums --ref practice-001 --wait

read -rp 'Enter the printed run ID ' RUN_ID
export RUN_ID
gradellm evidence "$RUN_ID" --deterministic-only
gradellm report "$RUN_ID"
gradellm queue
```

For `grade --wait`, exit codes are 0 for a pass, 1 for a fail, 2 for review
and 3 for an error or missing grade. `--require-judges` checks availability
before upload. Use `gradellm judge` for a single criterion and place
`--json` before the command for machine-readable output.

```python
import os
from gradellm_client import GradeLLM

with GradeLLM() as client:
    run = client.run(os.environ["RUN_ID"])
    print(run.status)
    if run.grade:
        print(run.grade.percentage, run.grade.released_at)
    for result in client.run_evidence(run.id, "tests"):
        print(result["key"], result["summary"])
```

For a quick assessment, use `client.judge()` with text or `client.judge_file()`
with a file and criterion. For saved work, `client.runs()` returns summaries.
Fetch a run by ID for criterion details.
`client.grade(..., wait=True)` polls with backoff. Use a distinct external
reference per attempt. If the connection breaks during upload, check for
the saved attempt before retrying. See the [pipeline SDK examples](grading-pipelines.md#python-sdk)
for publishing and comparing versions.

## Integrations

Use the [connections guide](integrations.md) to configure course platforms,
repositories, storage, notifications and signed webhooks. Map external
assignment IDs before syncing. Check the source preview where supported
and confirm the imported submissions in **Activity**.

Create a connection per recipient. Restrict delivery to the intended
assignments. An empty `config.delivery_assignments` list covers the workspace.
Route `run.completed` and `run.needs_review` to staff. Subscribe grade
recipients to `grade.released`. Gradebook and commit updates require an
import signed for the corresponding connection. Check each destination’s
activity separately. A recorded grade does not confirm receipt.

## Security

- Assign roles and service keys in **Access**. Keep the last owner in place.
  Copy secrets when issued or rotated. Rotation invalidates the previous key.
- Use the [Docker sandbox](../backend/gradellm/sandbox/providers.py) for
  untrusted code. It runs as a non-root user with a read-only root filesystem,
  a writable workspace, dropped capabilities and resource limits. Leave
  networking disabled. The `local` provider offers no isolation.
- Keep Docker socket access on dedicated isolated workers. Anyone controlling
  that socket can control the host. Keep provider secrets out of sandbox
  images and protect screenshots, transcripts and exported grades.
- The [connector egress policy](../backend/gradellm/integrations/egress.py)
  checks URLs, ports and resolved addresses. The protected client connects
  to an approved address with the original host and disables redirects.
  Review any `GRADELLM_EGRESS_ALLOW_HOSTS` exceptions before deployment.
- Review the [security policy](../SECURITY.md) and [webhook guidance](integrations.md#webhooks)
  before accepting external submissions.

## Self-hosting

The [Docker Compose stack](../docker-compose.yml) serves the console on port
3000 and API on 8000. Celery Beat schedules polling and periodic recovery.
[Select a judge](preview.md#choose-a-judge) before grading a practice submission.

For Kubernetes, [Helm](../infra/helm/gradellm/README.md) supports separate
worker pools and optional queue-based scaling. [Kustomize](../infra/k8s/README.md)
uses a shared pool. The [deployment guide](deployment.md) also covers
OpenTofu and Ansible. Run migrations before rollout. Ensure every routed
queue has a consumer and workers can read the same storage as the API.

### Shared files and exports

Setting `AWS_STORAGE_BUCKET_NAME` selects S3-compatible storage. The API and
workers need the same private bucket and endpoint. Uploads and confirmed
CSV or JSON submission imports save originals under `assets/<workspace>/`.
Import previews and **Judge anything** leave this prefix unchanged. Earlier
text-only submissions without a storage key remain in PostgreSQL.
An [S3 source connection](integrations.md) reads a course inbox with its own
credentials. Syncing a submission copies the files into GradeLLM storage.

Workers verify stored originals before staging them in an isolated reviewer’s
workspace. Assignment ZIP files go under `exports/<workspace>/<job-id>/`.
Treat signed download links as private. Anyone holding a valid link can fetch
the archive. Follow the [MinIO migration and verification guide](minio.md)
before changing stores. Check `checks.storage` on `GET /api/v1/health/`
and run a practice upload and export to verify worker access.

### Health and recovery

Monitor `/api/v1/health/live/` and `/api/v1/health/ready/` separately.
Check queue age, worker errors, model availability and review rates alongside
HTTP latency. Back up PostgreSQL and uploaded files together. Follow the
[operations runbooks](operations.md) for alerts, retention and recovery.

## Testing boundaries

[CI](../.github/workflows/ci.yml) covers the backend, SDK, console and browser
flows. Some tests use seeded workspaces or controlled responses. Connector
contract tests exercise payloads and signatures. Verify each real account
with a private destination before publishing learner results.

- [Voice recording](../frontend/e2e/voice.spec.ts) covers local WAV capture
  and inspection. [OCR checks](../frontend/e2e/judge-editor.spec.ts) cover
  extracted text or an explicit error when Tesseract is unavailable.
- [Agent media tests](../backend/tests/test_native_agent_media.py) intercept
  model requests to verify who receives each attachment, size limits and
  failure handling. Verify the deployed model with a private practice pair.
- [Storage delivery tests](../backend/tests/test_storage_delivery.py) check
  tenant boundaries, corrupt files and isolated reviewer copies. The
  [live MinIO suite](../backend/tests/test_minio_live.py) requires an isolated
  test bucket and `GRADELLM_LIVE_MINIO=1`. It checks imports, grading with a
  scripted reviewer and signed ZIP downloads. The separate S3 source check
  also requires a configured test source.

Live model tests require explicit configuration and may incur charges.
The [acceptance record](end-to-end-qa.md) describes specific environments.
Run separate [browser and desktop checks](interactive-testing.md) with your
sandbox image. Use [capacity measurements](capacity.md) to design a load
test with representative data, concurrency and provider limits.

## Source layout

| Location | Responsibility |
| --- | --- |
| [Backend](../backend/gradellm/) | Django, REST API, Celery, workspace access and grading |
| [Console](../frontend/src/) | Next.js pages, API proxy and shared components |
| [Browser tests](../frontend/e2e/) | Playwright workflows |
| [Python client](../sdk/python/gradellm_client/) | SDK, response models and CLI |
| [Infrastructure](../infra/) | Images, deployments, monitoring and load profiles |
| [Plugin loader](../backend/gradellm/core/plugins.py) | Installed packages using the `gradellm.plugins` entry point |

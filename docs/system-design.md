# How GradeLLM grades a submission

Follow one attempt from **Grade work** to a result a learner can read. The
submission holds the work. A run evaluates that work against one rubric version.
The grade has its own release time, so an instructor can inspect a finished
run before students see it.

## Kubernetes service map

[![Kubernetes Ingress routes web and API traffic. Django and Celery share PostgreSQL and private file storage. Redis queues each run. A worker can call a sandbox or use LiteLLM before scoring. Review controls release.](../frontend/public/guides/grade-system-overview.svg)](assets/diagrams/grade-system.svg)

[Detailed service map](assets/diagrams/grade-system.svg) · [Print map (PNG)](assets/diagrams/grade-system.png) · [Web guide](https://gradellm.dwin.codes/docs/system-design#kubernetes) · [Docker Compose topology](assets/diagrams/deployment.png) · [Design rationale](architecture.md)

Follow the green arrows from left to right to trace one run. Gray lines mark shared data. Dashed lines connect the worker to optional sandboxes and model providers. Scoring and release are application steps. The [Helm chart](../infra/helm/gradellm/README.md) runs them in existing processes.

| Boundary | What to verify |
| --- | --- |
| Client to cluster | With [Ingress](../infra/helm/gradellm/templates/ingress.yaml) enabled, `/` reaches Next.js and `/api` reaches Django. Test the console and `/api/v1/health/ready/` through the same host. |
| API to worker | Supply PostgreSQL, Redis and private object storage. Check that a worker can read the [original upload](minio.md) and that the API can download a worker-built export. |
| Worker to sandbox | Give sandbox access only to the runner and agent pools. The [direct Kubernetes driver](kubernetes-sandbox.md) creates a Pod for each session. [OpenSandbox](opensandbox.md) needs its own service. |
| Worker to model | Confirm the route in [Model gateway](platform.md#model-gateway). A direct provider call can succeed even if the optional [LiteLLM service](#model-routing-with-litellm) is down. |
| Metrics to operators | The optional [ServiceMonitors](../infra/helm/gradellm/templates/servicemonitor.yaml) expose API and worker targets to an existing Prometheus installation. Configure Grafana and Alertmanager separately. |

[![Six stages in the interactive system design guide](assets/screenshots/system-design.jpg)](http://localhost:3000/docs/system-design)

The [interactive guide](http://localhost:3000/docs/system-design) follows one attempt through the API, queue, workers and release policy. It includes the model gateway, cache behavior and a Kubernetes rollout.

## 1. Save the work and request a grade

In the Docker preview, the [Next.js API proxy](../frontend/src/app/api/%5B...path%5D/route.ts)
forwards browser requests to `http://api:8000`. The [Grade work screen](../frontend/src/app/grade/setup.tsx)
makes two requests so an instructor can retry grading without uploading the files again.

| Request | What survives the request |
| --- | --- |
| `POST /api/v1/submissions/` with `auto_evaluate: false` | The submission ID, learner and assignment links, detected assets and their content hashes. |
| `POST /api/v1/runs/` | A run ID, rubric reference, resolved options and dispatch state. Guided runs also record the reviewed attempt and brief revision, plus the selected tests and their fingerprints. |

The [API](../backend/gradellm/api/views.py) checks workspace permissions.
[Run admission](../backend/gradellm/evaluation/services.py) checks the tenant,
concurrency limit and budget, then locks and reloads the rubric. Once a run
uses that version, subsequent rubric edits go into a new version. The run
ID is published after the transaction commits.

For saved work, the submission ID can stay the same when a connector replaces
an ungraded attempt. Guided grading sends `reviewed_attempt` and
`reviewed_brief` with the run request. The API locks the assignment before
the submission and checks the reviewed inputs. The worker checks them again
before grading. If either changed, open **Grade work**, inspect the current
files and instructions, then confirm a new run. If only queue capacity or
budget blocked admission, retry with the saved submission.

### Where data lives

| Store | Contents in Docker |
| --- | --- |
| PostgreSQL | Workspace records, submissions, imported text, asset paths, keys and hashes, rubric versions, run manifests, steps, evidence, grades and export jobs. |
| Django file storage | [Submission files](../backend/gradellm/submissions/storage.py) under `assets/<workspace>/` and ZIP archives under `exports/<workspace>/`. Base Compose uses the shared `media-data` volume. The [MinIO overlay](minio.md) stores these files in a private bucket. |
| Redis | Celery broker on database 0, task results on 1, shared application cache and rate limits on 2. |

Previewing a CSV or JSON submission import writes no files. Confirming it
with MinIO or S3 enabled saves each original file in the bucket alongside
its text in PostgreSQL. In filesystem mode these imports stay in PostgreSQL.
Migration skips earlier rows that have no storage key.

Back up PostgreSQL and its matching files together. When switching to MinIO,
[copy and verify existing objects](minio.md#copy-and-verify-files) before admitting new work.
All API and worker processes must agree on the storage backend and bucket.

### Dashboard reads and cache isolation

The browser first authenticates and the server checks the analytics permission.
The [overview cache](../backend/gradellm/analytics/overview.py) separates
workspaces, databases, reporting dates and time zones. A response is fresh for
10 seconds. While a refresh runs, a reader can reuse the prior snapshot for
up to 30 seconds from its creation. If the cache is unavailable, the overview
falls back to the database. The cache bypasses open database transactions.
Assignment reports, student grades and personal data never use this overview
cache. Use the run page when you need the current state of one grade.

PostgreSQL calculates the median and groups the distribution by grade and
score range. Only summary rows cross the connection. The exact median still
requires a database sort. For bulk reads of learner or submission directories
use [cursor pagination](capacity.md#directory-pagination) to avoid deep offsets.

## 2. Pick a worker for the whole run

[Placement](../backend/gradellm/evaluation/placement.py) builds a plan and
selects the most demanding worker pool it needs. For example, a Python
submission with instructor tests and a judge panel goes to `runner`. That
worker executes the plan, including the panel step. The run does not move
between queues at every step.

| Queue, in order of selection | When selected | Compose consumer |
| --- | --- | --- |
| `agent` | An agent needs an interactive sandbox | `worker-runner` |
| `runner` | The plan executes tests | `worker-runner` |
| `grader` | The plan needs a panel without sandbox work | `worker-grader` |
| `evaluation` | CPU analysis and other ordinary steps | `worker-evaluation` |

The [Compose stack](../docker-compose.yml) runs `worker-general` for
`default`, `integrations` and `exports`. Only `worker-runner` mounts the
Docker socket. It stages files under the same absolute path seen by the host
daemon, which starts the separate sandbox container. Any plan with executable
tests needs a runner, regardless of the judge.

The console listens on port 3000 and the API on 8000. Celery Beat schedules
polling, maintenance and recovery of pending work. To diagnose a delay,
check the scheduler and the consumer for the affected queue.

### Running at larger scale

The [Helm chart](../infra/helm/gradellm/README.md) can scale the seven worker
queues independently. [Kustomize](../infra/k8s/README.md) uses a shared pool.
Kubernetes workers signal local readiness after Celery starts consuming and
refresh a heartbeat file. Check queue age and completed jobs separately. A
process can still be alive when an upstream model is slow. Run the migration
Job once per release. Keep the database, object storage and Redis endpoints
consistent across API pods and workers. See the [release guide](deployment.md).

## 3. Gather evidence

The [orchestrator](../backend/gradellm/evaluation/orchestrator.py) records
the rubric fingerprint, asset hashes, registered worker and judge versions,
options and seed. It persists the steps and their dependencies, then runs
them in order. Eligible cache hits reuse earlier evidence. The manifest
describes the available software. The steps and evidence show what ran.

The [judge panel](../backend/gradellm/workers/meta.py) evaluates each
criterion with the available facts and excerpts. The choice of judge changes
what its opinion means.

- **Local heuristic.** The [heuristic](../backend/gradellm/judges/providers/heuristic.py)
  averages measured signals and accounts for violations. With excerpts but
  no measurements it starts at half credit. Its confidence is capped at
  0.35. Use this to exercise the workflow and inspect evidence.
- **Configured panel.** Available judges return assessments and reasoning.
  A missing or failed judge leaves a record in the evidence. Partial panels
  and panels without a verdict require review. GradeLLM only uses the
  heuristic when the configuration or request names it. Check **Judge arena**
  for the models and token usage that contributed to each score. Configured
  external models may receive submission excerpts.
- **Fresh verdicts.** In **Judge anything**, choose **Request a fresh verdict**
  or send `"refresh": true` to `POST /api/v1/judge/`. Rejudging a saved run
  also requests a fresh response. The ordinary `no_cache` run option controls
  step reuse separately. To verify a new call, check the recorded model,
  cache status and usage on the verdict. A configured credential alone
  cannot establish that a provider will answer.

### Sandbox sessions and model calls

The [runner](../backend/gradellm/sandbox/providers.py) checks that the files
belong to one submission in this workspace. It verifies the storage keys,
sizes and SHA-256 hashes before creating the sandbox. A missing or damaged
object stops staging, even when a text preview exists. Only the verified files
enter the workspace. The sandbox needs no bucket credentials.

A [reviewer configured for isolation](../backend/gradellm/agents/workspaces.py)
gets a fresh copy from the original submission. Edits in the shared session
stay there. Private sessions share the parent command budget.
[Docker](preview.md), [OpenSandbox](opensandbox.md) and
[direct Kubernetes](kubernetes-sandbox.md) use different protocols.
The [target mapping](sandbox-targets.md) binds approved drivers to workspaces.
Grade a practice submission to verify that an isolated reviewer can read the files.

### Model routing with LiteLLM

For a panel judge, the [model gateway](platform.md#model-gateway) selects a deployment and records usage. A direct route calls the configured provider. A proxy route sends the request to LiteLLM, which uses its own upstream credential. The [bundled model configuration](../infra/helm/gradellm/files/litellm.yaml) routes to OpenRouter.

1. In Helm, enable `litellm.enabled` and supply the configured secret. The [internal service](../infra/helm/gradellm/templates/litellm.yaml) listens on port 4000. In Docker, the [LiteLLM overlay](../docker-compose.litellm.yml) uses `http://litellm:4000/v1`.
2. Check [the proxy URL and credential](../backend/gradellm/gateway/transports/litellm.py) on the calling worker. Keep provider keys out of submissions and sandbox sessions.
3. Grade a practice answer using the proxy judge. Check **Judge arena** for the responding model and cache status, then verify a fresh request in **Model gateway** and the proxy logs. A cached verdict or the local heuristic can finish without a new network call.

## 4. Score, review and release

The [aggregator](../backend/gradellm/scoring/aggregator.py) groups evidence
by criterion and source, applies weights and adjustments, and saves scores
and review reasons. For example, a criterion worth 20 points with 60% judge
weight and 40% execution weight earns **17 points** if the judge gives 75%
and all tests pass, before adjustments. The calculation is
`20 × (0.60 × 0.75 + 0.40 × 1.00)`.

If the execution step produces no scorable result, the aggregator divides
by the sum of the active weights. In this example the judge alone would
produce **15 points**. A selected test suite returning no results also
triggers review. A missing result and a failed test have different effects.

The orchestrator also generates feedback and raises integrity flags.
[Follow-up tasks](../backend/gradellm/evaluation/tasks.py) then use the
run's status.

| What you see | What to inspect |
| --- | --- |
| **Needs review** | Check the criterion, test results and judge reasoning. Low confidence, changed or missing tests, and failed blocking tests can all trigger review. |
| **Completed** | Check the grade's `released_at`. [Automatic release policy](../backend/gradellm/configuration/policy.py) can allow, delay or hold publication. |
| **Released** | The learner can read the released result. For an external destination, check the connection's sync log separately. |

An authorized reviewer can [override points, release or hold a grade](../backend/gradellm/actions/review.py).
Release updates the grade and feedback report. When enabled, the
[connector registry](../backend/gradellm/integrations/registry.py) delivers
`grade.released` to active, subscribed destinations and logs each attempt.
Holding a grade again cannot recall a message already sent.

To trace a disputed result, open the run's **Breakdown**, select the
criterion, then inspect **Tests** and **Judge arena**. Use **Compare** for
two attempts. Different timestamps and submission IDs alone tell you
nothing about whether the rubric or grading configuration changed.

## 5. Download a ZIP archive

An export is a separate request. With `analytics.read`, submit an assignment
or run IDs to `POST /api/v1/export-jobs/`. The `exports` worker builds the ZIP
and manifest, stores the archive and marks the job ready. Poll
`GET /api/v1/export-jobs/<id>/` for its `download_url` and `expires_at`.

Keep the URL private. Anyone holding it can download the ZIP while it is
valid. [Django checks the signature](../backend/gradellm/exports/signing.py),
workspace, job, object key and expiry before serving the file. The browser
never needs direct access to MinIO.

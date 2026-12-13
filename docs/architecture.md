# Architecture

A run can earn **75/75** and still need review. Suppose a 100-point rubric
has an optional 25-point criterion scored entirely by a judge. If that
judge returns no verdict, the aggregator excludes the criterion from the
total and flags the failed review.

![From upload through tests, judges and rubric scoring to feedback](assets/illustrations/grading-flow.png)

The [service map](assets/diagrams/grade-system.svg) shows where the API hands
work to Celery and which services share storage. [Follow one attempt](system-design.md)
to see what happens at each handoff. For deployment and incident response,
see the [deployment guide](deployment.md) and [operations runbooks](operations.md).

<a id="the-one-constraint-everything-follows-from"></a>

## How a grade is calculated

The [orchestrator](../backend/gradellm/evaluation/orchestrator.py) saves
measurements, judgments and errors as [evidence](../backend/gradellm/evidence/models.py).
Inspect a criterion in **Breakdown** or query the [evidence API](interactive-testing.md).

The [aggregator](../backend/gradellm/scoring/aggregator.py) groups current
evidence by source and divides the weighted sum by the sum of the active weights.
Instructor tests contribute their pass ratio once. Individual cases remain
available for inspection. Penalties, bonuses and blocking checks affect
criterion points. A failed critical criterion can cap the overall grade
below the passing threshold.

[Confidence](../backend/gradellm/scoring/calibration.py) is a heuristic
based on coverage, evidence volume, deterministic checks, judge agreement
and worker errors. Each rubric sets thresholds for confidence and disagreement.

An inapplicable optional criterion carries no low-confidence warning.
Incomplete panels, missing verdicts and failed agent reviews trigger review
even on optional criteria. Missing or changed instructor tests can also
require review. In a [staged pipeline](grading-pipelines.md), an incomplete
judge stage fails the run before aggregation.

### Review and release

[Follow-up tasks](../backend/gradellm/evaluation/tasks.py) send a review
notification for `needs_review` and check automatic release for `completed`.
Check `Grade.released_at` to see whether the grade is published.

| Operation | Effect on the saved result |
| --- | --- |
| [Override](../backend/gradellm/actions/review.py) | Editing one criterion recalculates the grade from saved scores and regenerates feedback. |
| [Rejudge](../backend/gradellm/actions/rejudge.py) | A fresh panel reviews selected criteria using existing evidence. Prior verdicts stay active until replaced. Staff corrections on other criteria stay intact. Staged pipelines require a full rerun. |
| [Automatic release](../backend/gradellm/configuration/policy.py) | The task locks the grade and checks current policy, flags, confidence, disagreement, integrity and any delay. Late deductions update the grade and feedback together. Duplicate tasks leave released grades unchanged. |
| [Manual release or hold](../backend/gradellm/actions/review.py) | Reviewers record a reason. Release timestamps the grade and report. A hold clears both timestamps and returns the grade to review. |

A hold or score revision after publication requires another manual release,
even if a delayed task runs later. Withdrawing a grade cannot recall a
delivery to an external gradebook.

## Request paths

<a id="the-read-path--synchronous-milliseconds"></a>

### The read path — synchronous

The console’s [Next.js proxy](../frontend/src/app/api/%5B...path%5D/route.ts)
forwards requests to [Django](../backend/gradellm/api/urls.py). Most views
read PostgreSQL. The [workspace overview](../backend/gradellm/analytics/overview.py)
can show a cached summary during refresh. [Read benchmarks](capacity.md)
cover ordinary requests. Downloads also depend on storage and file size.

<a id="the-grading-path--asynchronous-seconds-to-minutes"></a>

### The grading path — asynchronous

`POST /api/v1/submissions/` starts grading by default. The console’s
[Grade work screen](../frontend/src/app/grade/setup.tsx) sends
`auto_evaluate=false` and then calls `POST /api/v1/runs/` separately.
The [multipart guide](multipart.md) shows how to use `grading_request_id`
to retry either request without creating a second attempt or run.

[Run admission](../backend/gradellm/evaluation/services.py) checks the
workspace, budget and concurrency limits, then saves the rubric and options.
Guided grading also records the reviewed attempt, brief and selected test
fingerprints. The API saves `pending_queue` and publishes after commit.

[Placement](../backend/gradellm/evaluation/placement.py) picks one queue for
the whole [plan](../backend/gradellm/evaluation/graph.py). A run combining
tests and a panel executes both on the runner. The manifest lists registered
workers and judges. Step records show actual execution and cache hits.

- **Redelivery** resumes unfinished steps under a [run lock](../backend/gradellm/evaluation/locking.py)
  after rechecking reviewed inputs.
- **Replay** creates a run with the original rubric and options. Eligible
  steps reuse results within the workspace when [cache keys](../backend/gradellm/workers/base.py)
  match. Keys include file paths and hashes, worker versions, configuration
  and upstream output. `no_cache` disables step reuse. [Model responses](#the-model-gateway)
  have a separate cache.

<a id="the-delivery-path--asynchronous-at-least-once"></a>

### The delivery path

After release, the [connector registry](../backend/gradellm/integrations/registry.py)
checks event settings, subscriptions and assignment scope.
[Gradebook delivery](../backend/gradellm/integrations/delivery.py) uses
signed import details for returns to the source and administrator-defined
mappings for write-only gradebooks.

Check the `SyncLog` of each [connection](integration-accounts.md) for delivery
attempts. A connector exception is logged and other destinations can still
receive the grade. Out-of-scope destinations are skipped without an attempt.

### Original files and export archives

Django’s `default_storage` uses a shared volume in base Compose or a
private S3-compatible bucket with the [MinIO overlay](../docker-compose.minio.yml).
PostgreSQL tracks the same object keys in either configuration.

| Stage | File handling |
| --- | --- |
| [Ingest](../backend/gradellm/submissions/services.py) | The workspace, SHA-256 digest and filename determine the `assets/` key. The asset records the original path, key, byte count and digest. |
| [CSV and JSON imports](../backend/gradellm/exports/transfer.py) | Preview validates rows. Applying saves text in PostgreSQL and, with S3 or MinIO enabled, UTF-8 files in storage. Earlier rows without keys stay inline. |
| [Worker read](../backend/gradellm/submissions/storage.py) | Workers verify the workspace key, size and hash. A missing object fails the read even when a text preview exists. |
| [Sandbox staging](../backend/gradellm/sandbox/providers.py) | The runner verifies that all files belong to one submission in the workspace. Drivers receive relative paths and verified bytes. Storage credentials stay with the service. |
| [Isolated review](../backend/gradellm/agents/workspaces.py) | Each isolated reviewer starts from the original inputs, including when another reviewer has edited a copy. |
| [ZIP export](../backend/gradellm/exports/services.py) | The worker stores a ZIP of reports and a manifest under `exports/<workspace>/<job-id>/` and records the archive key, size and expiry. |

Database rollback cannot undo an object write. Several submissions can
share a key. [Check references](minio.md#what-goes-into-the-bucket)
before cleanup.

Anyone holding a [signed link](../backend/gradellm/exports/signing.py) can
download the archive. Keep it out of logs and shared tickets. The
[download endpoint](../backend/gradellm/exports/views.py) checks signature
age, active workspace, job readiness, expiry and current object key.

## The layers

| Responsibility | Entry points under [`backend/gradellm/`](../backend/gradellm/) |
| --- | --- |
| Request and permissions | [API views](../backend/gradellm/api/views.py), [tenant resolution](../backend/gradellm/tenancy/resolution.py) |
| Grading inputs | [Submissions](../backend/gradellm/submissions/services.py), [rubrics](../backend/gradellm/rubrics/models.py) |
| Execution | [Orchestration](../backend/gradellm/evaluation/orchestrator.py), [workers](../backend/gradellm/workers/), [judges](../backend/gradellm/judges/), [agents](../backend/gradellm/agents/) |
| Results | [Scores and overrides](../backend/gradellm/scoring/models.py), [feedback generation](../backend/gradellm/feedback/generator.py), [release policy](../backend/gradellm/configuration/policy.py) |
| Distribution | [Integrations](../backend/gradellm/integrations/), [notifications](../backend/gradellm/notifications/), [exports](../backend/gradellm/exports/) |

## Configuration resolution

The [resolver](../backend/gradellm/configuration/resolution.py) applies
deployment defaults, workspace settings and enabled assignment overrides
in that order. Nested dictionaries merge by key. Lists replace earlier
lists, so an assignment can replace the entire judge panel.

The cache stores overrides for 120 seconds. Keys include the workspace,
assignment, configuration and feature flag generations, and a hash of the
defaults. Use `source_map` to trace a value to its layer.

## Multi-tenancy

A workspace is a `Tenant` in the database. [HasTenant](../backend/gradellm/api/permissions.py)
resolves the active workspace after authentication. A user with one active
membership can omit `X-Tenant`. Users with several memberships must select
one. An API key is bound to its workspace and a conflicting header fails
resolution.

[Role permissions](../backend/gradellm/tenancy/models.py) and API key scopes
control operations. The [run views](../backend/gradellm/api/views.py) restrict
learners with `run.read_own` to their own released grades. Feedback also
requires a released report. [Learner citations](../backend/gradellm/configuration/policy.py)
follow the workspace’s evidence-sharing and redaction settings and exclude
private human review records.

## Untrusted input

**Submission code.** The [Docker provider](../backend/gradellm/sandbox/providers.py)
runs submissions as UID 65534 with a read-only root, a writable workspace, dropped
capabilities and limits on processes, memory, CPU and file size. Network
access is off by default and subject to the runner’s ceiling. For remote
execution, check the configured [sandbox target](sandbox-targets.md) and
the isolation settings for [OpenSandbox](opensandbox.md) or
[Kubernetes](kubernetes-sandbox.md).

**Connector URLs.** The [egress client](../backend/gradellm/integrations/egress.py)
checks the scheme, credentials in the URL, port and resolved addresses. By
default it requires HTTPS and public addresses. It connects to an approved
address with the original host and TLS identity. Redirects are off by
default. Review any host exceptions when configuring a private service.

## The model gateway

The [router](../backend/gradellm/gateway/router.py) selects deployments,
tracks cooldowns and handles fallback according to the failure type.
[Panel workers](../backend/gradellm/workers/meta.py) can send facts, excerpts
and supported media to external providers. The [offline heuristic](../backend/gradellm/judges/providers/heuristic.py)
uses local inputs. [Agent selection](../backend/gradellm/workers/agent_inputs.py)
checks for available reviewers with sandbox support.

For a fresh response on a saved run, rejudge the criterion. This bypasses
step reuse and changes the model cache key. To verify which model answered,
inspect the verdict’s model, cache status and token usage.

Reported costs depend on the transport. [OpenRouter](../backend/gradellm/gateway/transports/openrouter.py)
uses the response’s usage cost. [LiteLLM](../backend/gradellm/gateway/transports/litellm.py)
checks its cost header and usage block. Both can record zero when cost data
is absent. [Anthropic](../backend/gradellm/gateway/transports/anthropic.py)
estimates cost from token counts and deployment prices.

## Deployment

[Base Compose](../docker-compose.yml) runs the Next.js console, Django API,
PostgreSQL, Redis, Celery Beat and four Celery worker services. Redis handles
the broker, task results, shared cache and rate-limit counters. If the
[API throttles](../backend/gradellm/api/throttling.py) cannot enforce a
limit, they log `throttle.unenforced` and allow the request.

| Service | Queues | Work |
| --- | --- | --- |
| `worker-evaluation` | `evaluation` | Static analysis and other runs without a panel or sandbox |
| `worker-grader` | `grader` | Panel runs without sandbox work |
| `worker-runner` | `runner`, `agent` | Executable tests and interactive agents |
| `worker-general` | `default`, `integrations`, `exports` | Release checks, housekeeping, connector tasks and archives |

Only `worker-runner` mounts the Docker socket. The host daemon and runner
must see the staging directory at the same absolute path. Back up PostgreSQL
and the private bucket or shared volume together. When switching storage
backends, [copy existing objects under the same keys](minio.md#copy-and-verify-files).

Celery Beat schedules polling and recovery of unsent tasks. If work stalls after a broker outage, check `pending_queue` and
`pending_followup` on the run and the [recovery tasks](../backend/gradellm/evaluation/tasks.py).

<a id="what-is-deliberately-not-here"></a>

## Limits of static checks

The [web accessibility worker](../backend/gradellm/workers/structured.py)
reads submitted markup. It cannot see elements added by JavaScript at
runtime. The [CAD and mesh workers](../backend/gradellm/workers/geometry.py)
can report entities, layers, faces and bounding boxes where the format
permits. For binary DWG the worker reads only the version marker. These
checks cannot establish whether a part can be manufactured.

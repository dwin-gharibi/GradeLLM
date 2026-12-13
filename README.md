<p align="center">
  <img src="docs/assets/branding/mark.png" width="84" alt="GradeLLM logo">
</p>

<h1 align="center">GradeLLM, grade but lovely!</h1>

<p align="center">
  Self-hosted grading for code, notebooks, reports and media.<br>
  Set the rubric, run the checks and show learners where each point came from.
</p>

<p align="center">
  <a href="#run-the-docker-preview">Quick start</a> ·
  <a href="docs/tour.md">Product tour</a> ·
  <a href="docs/README.md">Guides</a> ·
  <a href="#build-against-the-api">API and SDK</a> ·
  <a href="#system-design">System design</a> ·
  <a href="docs/deployment.md">Deploy</a>
</p>

<p align="center">
  <a href="docs/first-evaluation.md"><picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/illustrations/grading-flow.png">
    <img src="docs/assets/animations/grading-flow.gif" width="920" alt="A submitted program passes through instructor tests and a panel of judges before a reviewer checks the score.">
  </picture></a>
</p>

## What did the student get right?

In this practice run, Ada's cache implementation passed every execution check. She earned **40 of 45 points for correctness**. The breakdown shows the other evidence that counted, including code analysis and the judge's assessment. An instructor can inspect each finding and correct the grade before Ada sees it.

[![Completed LRU cache assignment with the 83.1 out of 100 score, unreleased status and correctness breakdown](frontend/public/guides/graded-submission.jpg)](docs/tour.md#review-a-result)

## Run the Docker preview

Run Docker Compose from the repository root on a private development machine. Compose reuses the existing database and media volumes. **If this installation uses MinIO, follow the [MinIO startup guide](docs/minio.md#start-and-check-the-application) instead** so every worker uses the same files.

[Configure an online judge](docs/preview.md#choose-a-judge) before grading. Only use trusted practice files. The runner can control the Docker daemon, and Compose publishes the console, API, PostgreSQL and Redis ports on the host. The daemon and runner need the same [sandbox directory](docs/deployment.md#docker-preview). On Linux with a local Docker socket, set its group before starting.

```sh
export DOCKER_GROUP_ID="$(stat -c %g /var/run/docker.sock)"
```

```sh
docker compose -f docker-compose.yml build api frontend sandbox-image
docker compose -f docker-compose.yml up -d --no-build
docker compose -f docker-compose.yml ps --all
```

The API applies migrations on startup. The frontend serves a prebuilt Next.js application. The `sandbox-image` preparation container should exit with code 0.

1. Open **[localhost:3000](http://localhost:3000)**. [Create a workspace](http://localhost:3000/signin/new) if registration is enabled, or [sign in](http://localhost:3000/signin).
2. Under **Grade work**, follow the [first assignment](docs/first-evaluation.md). A single negative-number test distinguishes two Python solutions that both pass a positive example.
3. Open **Tests** to inspect the result, then **Breakdown** to see how the rubric counted it. Keep the practice grade private or review and release it.

Check **Judge arena** for the responding model and usage. A new model call can incur charges. Review the [model routing guide](docs/system-design.md#model-routing-with-litellm) before sending real learner work.

[Console health](http://localhost:3000/api/v1/health/) · [Direct API health](http://localhost:8000/api/v1/health/) · [Searchable guides](http://localhost:3000/docs) · [Preview settings and shutdown](docs/preview.md)

## Grade a class

<img align="right" src="docs/assets/illustrations/submission.png" width="112" alt="Stack of submitted source files">

### Collect the work

Paste a short answer into **Judge anything** for a one-off assessment. Use **Grade work** for a saved assignment with attempts, grades and feedback. Upload several files at once or [import a roster and submissions](docs/data-transfer.md) from CSV or JSON. Preview the rows before applying them.

[File formats and media](docs/platform.md#multilingual-text-and-media) · [Multipart uploads](docs/multipart.md) · [Classroom walkthrough](docs/tour.md)

| Check a snippet in the editor | Read a saved submission |
| --- | --- |
| [![Python editor beside judge and scoring options](frontend/public/guides/judging-editor.jpg)](docs/tour.md) | [![A learner's source file open with line numbers and file search](docs/assets/screenshots/submission-reader.jpg)](docs/tour.md#follow-a-submission) |

<img align="right" src="docs/assets/illustrations/tests.png" width="112" alt="Three layers of instructor checks">

### Decide what counts

How much should a correct but slow solution earn? Change the rubric weights and watch the score move for the same answer. In a saved rubric, set criterion points, evidence weights and review thresholds. A zero-weight test suite can report results without contributing execution points.

[![A screen recording of the rubric calculator changing the weight of correctness and recalculating the total](docs/assets/animations/rubric-weights.gif)](docs/tour.md#decide-what-counts)

[Edit a rubric](docs/configuration.md) · [Define tests](docs/interactive-testing.md) · [Build a grading pipeline](docs/grading-pipelines.md)

<img align="right" src="docs/assets/illustrations/judges.png" width="112" alt="A panel of independent reviewers">

### Assign reviewers and inspect their work

Give each [grader agent](docs/interactive-testing.md#set-up-an-agent-team) a brief, a harness and an explicit set of tools. Choose a [sandbox](docs/sandbox-targets.md) for execution. Add [skills, plugins](docs/extensions.md) and [web research](docs/research.md) when a task needs them. Check the tool transcript and the evidence cited for each verdict.

For images and voice, choose a model that accepts the [original media](http://localhost:3000/docs/agents#voice-and-images). A transcript can show what a learner said. An assessment of pronunciation needs the audio.

| Choose the grading criteria | Check the judge's explanation |
| --- | --- |
| [![Rubric editor with criterion weights and version information](docs/assets/screenshots/rubric-library.jpg)](docs/configuration.md) | [![An online judge identifies both measurements in a motion report and awards ten points](docs/assets/screenshots/online-verdict.jpg)](docs/end-to-end-qa.md#online-grading-and-review) |

<img align="right" src="docs/assets/illustrations/feedback.png" width="112" alt="A reviewed score with a check mark">

### Review and release

Compare runs side by side. Open a criterion to check the point difference, then follow its evidence back to a file, test or verdict. If a requested judge fails to respond, the grade can require review even when the criterion was optional.

An instructor can hold a grade or correct it with a private reason. Changing a released score withdraws it until the instructor releases the revision. Learners see the released feedback, while private reviewer notes stay with staff.

[![Comparison of two LRU submissions showing the difference in correctness, documentation and code quality](docs/assets/screenshots/compare-runs.jpg)](docs/tour.md#review-a-result)

[View the score calculation](docs/assets/diagrams/scoring.png) · [Review a correction](docs/first-evaluation.md#4-review-the-result) · [Download grades and reports](docs/data-transfer.md)

## Connect the course

Choose where students submit work and where results should go. The [connector directory](http://localhost:3000/docs/connectors) lists 160 adapters. Each provider supports its own combination of imports, grade delivery and notifications. The recording shows the route picker. Connecting an account requires [provider credentials and an assignment mapping](docs/integration-accounts.md).

[![Screen recording of selecting submission sources and result destinations and reading the updated route](docs/assets/animations/connectors.gif)](docs/integrations.md)

Use **Sync now** to verify the first import before scheduling more. Before enabling automatic delivery, check a practice import and verify the learner, assignment and attempt at the destination. Moodle delivery uses the imported attempt number, including attempt zero.

| Configure an import | Choose a notification destination |
| --- | --- |
| [![The connector guide lists GitLab setup fields and required credentials](docs/assets/screenshots/connector-setup.jpg)](docs/integration-accounts.md) | [![Push integrations filtered by delivery capability](frontend/public/guides/push-destinations.jpg)](docs/integrations.md) |

## System design

Follow a submission through the [Kubernetes deployment](infra/helm/gradellm/README.md). The map shows where a run can call a model, open a sandbox or wait for an instructor. Select the diagram to zoom in.

[![GradeLLM on Kubernetes. Ingress routes the console and API. Django and Celery share PostgreSQL and MinIO or S3. Redis dispatches each run to one worker. Optional branches show sandbox sessions, LiteLLM and staff review.](docs/assets/diagrams/grade-system.png)](docs/assets/diagrams/grade-system.svg)

| Component | Responsibility |
| --- | --- |
| **Ingress, Next.js and Django** | Kubernetes Ingress routes `/` to the console and `/api` to Django. In Docker the console proxies API requests. Django checks access, the selected attempt, the grading plan and budget. |
| **PostgreSQL** | Stores submissions, rubric versions, run manifests, evidence, scores, review history and release decisions. |
| **Redis and Celery** | Queue work after commit. A worker capable of the most demanding step runs the whole plan. Separate queues handle integration deliveries and exports. |
| **File storage** | The default preview uses a shared volume. [MinIO or S3](docs/minio.md) can hold original files and private export archives. Workers verify file hashes before staging sandbox copies. |
| **Sandboxes** | Run approved checks with resource limits through [Docker](docs/preview.md), [OpenSandbox](docs/opensandbox.md) or [Kubernetes](docs/kubernetes-sandbox.md). VM and CubeSandbox targets require an [operator-provided adapter](docs/sandbox-targets.md). |
| **Models and caching** | The [gateway](docs/platform.md#model-gateway) can call providers directly or use [LiteLLM Proxy](docs/system-design.md#model-routing-with-litellm). PostgreSQL stores reusable step results. Redis handles short-lived reads and rate limits. |
| **Operations** | Celery Beat schedules recovery and maintenance. [Prometheus, Grafana and Alertmanager](docker-compose.observability.yml) can track queue depth, worker activity and failures. |

[Trace a single attempt](docs/system-design.md) · [Grading pipeline](docs/assets/diagrams/pipeline.png) · [Architecture decisions](docs/architecture.md) · [Docker Compose diagram](docs/assets/diagrams/deployment.png)

## Build against the API

Create a scoped service key under **Members & API keys**. The [HTTP walkthrough](docs/multipart.md) includes the headers, permissions, example files and retry handling.

- **Grade immediately.** `POST /api/v1/submissions/` defaults to `auto_evaluate=true`. Check `evaluation.started` and the returned `evaluation.run_id` before requesting another run.
- **Review first.** Upload with `auto_evaluate=false`. Send `submission.id` as `submission` in `POST /api/v1/runs/` with `reviewed_attempt` and the `reviewed_brief` from grading options. Reuse the same `grading_request_id` when retrying an unchanged request.
- **Inspect and export.** Read `GET /api/v1/runs/{id}/` and `GET /api/v1/runs/{id}/evidence/`. Use `POST /api/v1/export-jobs/` to build a downloadable archive.

[Python SDK and CLI](sdk/python/README.md) · [OpenAPI](http://localhost:3000/api/schema/) · [Swagger UI](http://localhost:3000/api/docs/) · [ReDoc](http://localhost:3000/api/redoc/)

## Deploy and maintain

Choose a [deployment](docs/deployment.md) for your environment. [Ansible](infra/ansible/README.md) targets a single server. [Helm](infra/helm/gradellm/README.md) and [Kustomize](infra/k8s/README.md) support Kubernetes. Use [Terraform or OpenTofu](docs/deployment.md#terraform-and-opentofu) to provision infrastructure.

Before serving a class, [check a release](docs/deployment.md#verify-a-release) with your actual storage, runner, model and delivery destination. Test [backup and restore](docs/operations.md#backup-and-restore) with a matching database and file backup. Size workers using [measured capacity](docs/capacity.md) and consult the [QA record](docs/end-to-end-qa.md) for the environments covered.

[Backend](backend/README.md) · [Frontend](frontend/README.md) · [SDK](sdk/README.md) · [Infrastructure](infra/README.md) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)

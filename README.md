<p align="center">
  <a href="https://gradellm.dwin.codes"><img src="docs/assets/branding/gradellm.svg" width="1100" alt="GradeLLM, grade but lovely! A submission passes through tests and a panel of judges to produce a score."></a>
</p>

<p align="center">
  <strong>Self-hosted grading for code, notebooks, documents and media.</strong><br>
  Set the rubric. Run your tests. Give students a reason for every deduction.
</p>

<p align="center">
  <a href="https://gradellm.dwin.codes">Explore GradeLLM</a> &nbsp;·&nbsp;
  <a href="https://gradellm.dwin.codes/docs">Documentation</a> &nbsp;·&nbsp;
  <a href="#run-the-docker-preview">Quick start</a> &nbsp;·&nbsp;
  <a href="https://gradellm.dwin.codes/docs/api">API reference</a> &nbsp;·&nbsp;
  <a href="#system-design">Architecture</a>
</p>

<p align="center">
  <a href="https://github.com/dwin-gharibi/GradeLLM/actions/workflows/ci.yml"><img src="https://github.com/dwin-gharibi/GradeLLM/actions/workflows/ci.yml/badge.svg?branch=main" alt="Continuous integration"></a>
  <a href="https://github.com/dwin-gharibi/GradeLLM/releases"><img src="https://img.shields.io/github/v/release/dwin-gharibi/GradeLLM?color=087859" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-087859" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#run-the-docker-preview"><img src="https://img.shields.io/badge/Docker-Compose-23464a?logo=docker&amp;logoColor=white" alt="Docker Compose quick start"></a>
  <a href="infra/helm/gradellm/README.md"><img src="https://img.shields.io/badge/Kubernetes-Helm-23464a?logo=kubernetes&amp;logoColor=white" alt="Deploy to Kubernetes with Helm"></a>
  <a href="sdk/python/README.md"><img src="https://img.shields.io/badge/Python-SDK-23464a?logo=python&amp;logoColor=white" alt="Python SDK"></a>
  <a href="https://gradellm.dwin.codes/docs/api"><img src="https://img.shields.io/badge/OpenAPI-3.0.3-23464a?logo=openapiinitiative&amp;logoColor=white" alt="OpenAPI 3.0.3 reference"></a>
</p>

## Why did a solution that passed every test earn 83.1%?

Ada’s LRU cache passed every execution check. The rubric also counted static analysis, rule checks and a judge’s assessment. Together they earned **40 of 45 points for correctness**. Code quality and documentation accounted for the other 55 possible points.

[![Correctness 40 of 45, code quality 23.05 of 30 and documentation 20 of 25. The displayed total is 83.1 of 100, a B.](docs/assets/illustrations/evidence-trace.svg)](https://gradellm.dwin.codes/docs/evidence)

Open any criterion to inspect the evidence behind it. Instructors can correct a score before release and keep their review notes private. Students get the published feedback and can see what to improve.

[![Completed LRU cache assignment with the 83.1 out of 100 score, unreleased status and correctness breakdown](frontend/public/guides/graded-submission.jpg)](docs/tour.md#review-a-result)

| Start here | What you can try |
| --- | --- |
| [Try the rubric calculator](https://gradellm.dwin.codes/#rubric-weights) | Change the weights and see how the same work earns a different score. |
| [Grade a Python solution](https://gradellm.dwin.codes/docs/first-grade) | Write a question, add a negative test case and inspect a failed check. |
| [Connect a course](https://gradellm.dwin.codes/docs/connectors) | Find an import source and choose where reviewed results should go. |
| [Automate grading](https://gradellm.dwin.codes/docs/api-workflow) | Submit files, follow a run and retrieve the result through the API. |

The [public site](https://gradellm.dwin.codes) hosts examples and guides. To grade your own submissions, run a workspace on your infrastructure.

## Run the Docker preview

Use Docker Compose on a private development machine. The runner controls the Docker daemon, and the preview exposes the console, API, PostgreSQL and Redis on host ports. Use trusted practice files and review the [sandbox directory requirements](docs/deployment.md#docker-preview).

```sh
git clone https://github.com/dwin-gharibi/GradeLLM.git
cd GradeLLM
```

[Configure an online judge](docs/preview.md#choose-a-judge) before grading. On Linux with a local Docker socket, run `export DOCKER_GROUP_ID="$(stat -c %g /var/run/docker.sock)"`. If this workspace already uses MinIO, keep the [MinIO overlay](docs/minio.md#start-and-check-the-application) on every start.

```sh
docker compose -f docker-compose.yml build api frontend sandbox-image
docker compose -f docker-compose.yml up -d --no-build
docker compose -f docker-compose.yml ps --all
```

The API applies migrations on startup. The `sandbox-image` preparation container should exit with code 0.

1. Open [localhost:3000](http://localhost:3000). [Create a workspace](http://localhost:3000/signin/new) if registration is enabled, or [sign in](http://localhost:3000/signin).
2. In **Grade work**, follow the [first assignment](docs/first-evaluation.md). Add a test for `add(-1, -2) == -3` to catch solutions that only work for positive numbers.
3. Open **Tests** to check the result. **Breakdown** shows its contribution to the grade. **Judge arena** shows the responding model and usage. Review the evidence before releasing feedback.

Model calls can incur charges. Check [model routing](docs/system-design.md#model-routing-with-litellm) and your provider’s data policy before sending learner work.

[Console health](http://localhost:3000/api/v1/health/) · [Direct API health](http://localhost:8000/api/v1/health/) · [Preview settings and shutdown](docs/preview.md)

## Grade a class

<p align="center">
  <a href="https://gradellm.dwin.codes/docs/grading"><picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/illustrations/grading-flow.png">
    <img src="docs/assets/animations/grading-flow.gif" width="860" alt="Code submission, instructor tests, independent judges and a reviewed score.">
  </picture></a>
</p>

<img align="right" src="docs/assets/illustrations/submission.png" width="132" alt="Stack of submitted source files">

### Collect the work

Paste a short answer into **Judge anything** for a one-off assessment. Use **Grade work** for a saved assignment with attempts, grades and feedback. Upload several files at once or [import a roster and submissions](docs/data-transfer.md) from CSV or JSON. Preview the rows before applying them.

[File formats and media](docs/platform.md#multilingual-text-and-media) · [Multipart uploads](docs/multipart.md) · [Classroom walkthrough](docs/tour.md)

| Check a snippet in the editor | Read a saved submission |
| --- | --- |
| [![Python editor beside judge and scoring options](frontend/public/guides/judging-editor.jpg)](docs/tour.md) | [![A learner's source file open with line numbers and file search](docs/assets/screenshots/submission-reader.jpg)](docs/tour.md#follow-a-submission) |

<img align="right" src="docs/assets/illustrations/tests.png" width="132" alt="Three layers of instructor checks">

### Decide what counts

How much should a correct but slow solution earn? Change the rubric weights and watch the score move for the same answer. In a saved rubric, set criterion points, evidence weights and review thresholds. A zero-weight test suite can report results without contributing execution points.

[![A screen recording of the rubric calculator changing the weight of correctness and recalculating the total](docs/assets/animations/rubric-weights.gif)](docs/tour.md#decide-what-counts)

[Edit a rubric](docs/configuration.md) · [Define tests](docs/interactive-testing.md) · [Build a grading pipeline](docs/grading-pipelines.md)

<img align="right" src="docs/assets/illustrations/judges.png" width="132" alt="A panel of independent reviewers">

### Assign reviewers and inspect their work

Give each [grader agent](docs/interactive-testing.md#set-up-an-agent-team) a brief, a harness and an explicit set of tools. Choose a [sandbox](docs/sandbox-targets.md) for execution. Add [skills, plugins](docs/extensions.md) and [web research](docs/research.md) when a task needs them. Check the tool transcript and the evidence cited for each verdict.

For images and voice, choose a model that accepts the [original media](https://gradellm.dwin.codes/docs/agents#voice-and-images). A transcript can show what a learner said. An assessment of pronunciation needs the audio.

| Choose the grading criteria | Check the judge's explanation |
| --- | --- |
| [![Rubric editor with criterion weights and version information](docs/assets/screenshots/rubric-library.jpg)](docs/configuration.md) | [![An online judge identifies both measurements in a motion report and awards ten points](docs/assets/screenshots/online-verdict.jpg)](docs/end-to-end-qa.md#online-grading-and-review) |

<img align="right" src="docs/assets/illustrations/feedback.png" width="132" alt="A reviewed score with a check mark">

### Review and release

Compare runs side by side. Open a criterion to check the point difference, then follow its evidence back to a file, test or verdict. If a requested judge fails to respond, the grade can require review even when the criterion was optional.

An instructor can hold a grade or correct it with a private reason. Changing a released score withdraws it until the instructor releases the revision. Learners see the released feedback, while private reviewer notes stay with staff.

[![Comparison of two LRU submissions showing the difference in correctness, documentation and code quality](docs/assets/screenshots/compare-runs.jpg)](docs/tour.md#review-a-result)

[View the score calculation](docs/assets/diagrams/scoring.png) · [Review a correction](docs/first-evaluation.md#4-review-the-result) · [Download grades and reports](docs/data-transfer.md)

## Connect the course

Choose where students submit work and where results should go. The [connector directory](https://gradellm.dwin.codes/docs/connectors) shows which platforms can import submissions, accept grades or send notifications. Connecting an account requires [provider credentials and an assignment mapping](docs/integration-accounts.md).

[![Screen recording of selecting submission sources and result destinations and reading the updated route](docs/assets/animations/connectors.gif)](docs/integrations.md)

Use **Sync now** to verify the first import before scheduling more. Before enabling automatic delivery, check a practice import and verify the learner, assignment and attempt at the destination. Moodle delivery uses the imported attempt number, including attempt zero.

| Configure an import | Choose a notification destination |
| --- | --- |
| [![The connector guide lists GitLab setup fields and required credentials](docs/assets/screenshots/connector-setup.jpg)](docs/integration-accounts.md) | [![Push integrations filtered by delivery capability](frontend/public/guides/push-destinations.jpg)](docs/integrations.md) |

## System design

[Follow one attempt](https://gradellm.dwin.codes/docs/system-design) from upload to release. The arrows trace the grading path. The worker can run tests in an isolated sandbox and request a model judgment when the rubric calls for it.

<a href="docs/assets/diagrams/grade-system.svg"><picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="frontend/public/guides/grade-system-overview.png">
  <img src="frontend/public/guides/grade-system-overview.svg" alt="GradeLLM on Kubernetes. Django queues a run through Redis. One Celery worker collects evidence and scores the rubric. Django and Celery share PostgreSQL and MinIO or S3.">
</picture></a>

[Overview (PNG)](frontend/public/guides/grade-system-overview.png) · [Detailed Kubernetes map](docs/assets/diagrams/grade-system.svg) · [Print map (PNG)](docs/assets/diagrams/grade-system.png)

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

Use the [API reference](https://gradellm.dwin.codes/docs/api) with your workspace URL. Create a scoped service key under **Members & API keys**. The [HTTP walkthrough](docs/multipart.md) includes the headers, permissions, example files and retry handling.

- **Grade immediately.** `POST /api/v1/submissions/` defaults to `auto_evaluate=true`. Check `evaluation.started` and the returned `evaluation.run_id` before requesting another run.
- **Review first.** Upload with `auto_evaluate=false`. Send `submission.id` as `submission` in `POST /api/v1/runs/` with `reviewed_attempt` and the `reviewed_brief` from grading options. Reuse the same `grading_request_id` when retrying an unchanged request.
- **Inspect and export.** Read `GET /api/v1/runs/{id}/` and `GET /api/v1/runs/{id}/evidence/`. Use `POST /api/v1/export-jobs/` to build a downloadable archive.

[Python SDK and CLI](sdk/python/README.md) · [OpenAPI](http://localhost:3000/api/schema/) · [Swagger UI](http://localhost:3000/api/docs/) · [ReDoc](http://localhost:3000/api/redoc/)

## Deploy and maintain

Choose a [deployment](docs/deployment.md) for your environment. [Ansible](infra/ansible/README.md) targets a single server. [Helm](infra/helm/gradellm/README.md) and [Kustomize](infra/k8s/README.md) support Kubernetes. Use [Terraform or OpenTofu](docs/deployment.md#terraform-and-opentofu) to provision infrastructure.

Before serving a class, [check a release](docs/deployment.md#verify-a-release) with your actual storage, runner, model and delivery destination. Test [backup and restore](docs/operations.md#backup-and-restore) with a matching database and file backup. Size workers using [measured capacity](docs/capacity.md) and consult the [QA record](docs/end-to-end-qa.md) for the environments covered.

[Backend](backend/README.md) · [Frontend](frontend/README.md) · [SDK](sdk/README.md) · [Infrastructure](infra/README.md) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [PNG banner](frontend/public/guides/gradellm.png) · [MIT license](LICENSE)

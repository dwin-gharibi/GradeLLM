# GradeLLM backend

[Project](../README.md) · [Documentation](../docs/README.md) · [Docker preview](../docs/preview.md) · [API reference](../docs/platform.md#api)

Django provides the API for the [web console](../frontend/README.md) and [Python SDK](../sdk/README.md). Celery workers grade submissions, build archives and contact course systems. Both processes use the [backend image](../infra/docker/backend.Dockerfile).

## Trace a grade

Start with the [system walkthrough](../docs/system-design.md). For a specific result, follow its run ID through these stages.

| Stage | Code | What to check |
| --- | --- | --- |
| Accept work | [API routes](gradellm/api/urls.py), [views](gradellm/api/views.py), [connector tasks](gradellm/integrations/tasks.py) | Confirm the [workspace](gradellm/tenancy/resolution.py) and [permissions](gradellm/api/permissions.py). |
| Save an attempt | [Ingestion](gradellm/submissions/services.py), [file storage](gradellm/submissions/storage.py) | Match assignment, learner and attempt. Check that the API and workers can read the same files. |
| Plan a run | [Run service](gradellm/evaluation/services.py), [settings](gradellm/configuration/resolution.py), [test selection](gradellm/testing/selection.py) | Check the rubric version, judges and test suites saved for the run. |
| Execute steps | [Plan](gradellm/evaluation/graph.py), [queues](gradellm/evaluation/placement.py), [tasks](gradellm/evaluation/tasks.py), [orchestrator](gradellm/evaluation/orchestrator.py) | Find the worker consuming the selected queue and inspect retries. |
| Calculate points | [Evidence](gradellm/evidence/models.py), [scoring](gradellm/scoring/aggregator.py), [feedback](gradellm/feedback/generator.py) | Compare criterion weights with the [evidence behind each score](../docs/platform.md#grading-and-evidence). |
| Return the result | [Rejudging](gradellm/actions/rejudge.py), [review and release](gradellm/actions/review.py), [delivery](gradellm/integrations/delivery.py) | Check review holds, release state and the intended recipient. |

## Where to make a change

- [Workers](gradellm/workers/) produce evidence. [Instructor tests](gradellm/testing/) run through [sandbox providers](gradellm/sandbox/).
- [Judges](gradellm/judges/) implement providers and panels. [Graders](gradellm/graders/) define reviewer profiles and pipelines. The [gateway](gradellm/gateway/) routes model calls and [tracks spending](gradellm/spend/).
- For API changes, update serializers and OpenAPI annotations alongside the [schema](tests/test_api_schema.py) and [tenant isolation](tests/test_tenant_isolation.py) tests.
- For new queues, match the [Celery configuration](config/celery.py) and [settings](config/settings/) to a consumer in the [deployment files](../infra/README.md).

## Focused checks in Docker

From the repository root, add [development dependencies](requirements/dev.txt) and the [schema version](../VERSION) to a disposable test image.

```sh
docker compose -f docker-compose.yml build api
docker build -t gradellm/backend-checks:dev -f - . <<'DOCKERFILE'
FROM gradellm/backend:dev
USER root
RUN python -m pip install -r requirements/dev.txt && chown gradellm:gradellm /app
COPY VERSION /VERSION
USER gradellm
ENV DJANGO_SETTINGS_MODULE=config.settings.test
DOCKERFILE
docker run --rm --network none gradellm/backend-checks:dev python -m pytest \
  tests/test_api_schema.py tests/test_tenant_isolation.py tests/test_grading_selection.py
```

Rebuild after editing. [Test settings](config/settings/test.py) default to in-memory SQLite and eager Celery tasks. [Pytest](pytest.ini) skips live tests. [CI](../.github/workflows/ci.yml) also exercises PostgreSQL, Redis, deployment files and [browser workflows](../frontend/e2e/).

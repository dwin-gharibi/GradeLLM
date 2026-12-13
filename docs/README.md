# GradeLLM documentation

[Project](../README.md) · [Product tour](tour.md) · [Docker preview](preview.md) · [System design](system-design.md) · [Platform reference](platform.md)

## Start here

| I want to… | Guide |
| --- | --- |
| See how grading works | Follow the [illustrated tour](tour.md) or explore the console in the [Docker preview](preview.md). |
| Grade a Python solution | [Test two versions of an integer sum](first-evaluation.md). [Configure a judge](preview.md#choose-a-judge) and run the instructor test in a sandbox. |
| Explain or correct a score | [Inspect the evidence](interactive-testing.md), then [review the result and return feedback](tour.md#review-a-result). |
| Bring in a class | [Import CSV or JSON](data-transfer.md) or [connect a course account](integration-accounts.md). Test [collection and grade delivery](integrations.md) on a practice assignment. |

## Course design and development

- [Set grading defaults](configuration.md), [build a pipeline](grading-pipelines.md) and [run a benchmark against saved examples](evaluation-harness.md).
- [Configure an agent team](interactive-testing.md#set-up-an-agent-team), [add skills and inspection plugins](extensions.md) and [control access to public sources](research.md).
- [Trace a run through Django and Celery](system-design.md) or integrate with the [HTTP API](platform.md#api), [Python SDK](../sdk/README.md) and [multipart uploads](multipart.md).
- For local development, see [setup](setup.md) and the component guides for the [backend](../backend/README.md), [web console](../frontend/README.md) and [infrastructure](../infra/README.md).

## Follow a grading run

Open the [service map](assets/diagrams/grade-system.svg) alongside the [step-by-step guide](system-design.md). For a run you are investigating, start with the last record you can find.

| Last record | What to check next |
| --- | --- |
| Upload receipt | [Verify the saved attempt and request grading](multipart.md#5-grade-the-saved-attempt). |
| Pending run | [Identify the queue and worker](system-design.md#2-pick-a-worker-for-the-whole-run), then [check dispatch](troubleshooting.md). |
| Completed step | [Read the evidence](system-design.md#3-gather-evidence) to see which tests and judges contributed. |
| Grade | [Check the release decision](system-design.md#4-score-review-and-release) before sharing feedback. |
| Export job | [Trace the ZIP from storage to download](system-design.md#5-download-a-zip-archive). |

## Deployment and operations

1. [Choose a deployment](deployment.md) and [trace service dependencies](architecture.md).
2. [Configure shared storage](minio.md) and [back up PostgreSQL with its matching files](operations.md#backup-and-restore).
3. [Choose sandbox targets](sandbox-targets.md). See the provider guides for [OpenSandbox](opensandbox.md) and [direct Kubernetes](kubernetes-sandbox.md).
4. [Measure capacity](capacity.md) and [verify a release](deployment.md#verify-a-release). For incidents, start with [troubleshooting](troubleshooting.md) and the [runbooks](operations.md#runbooks).

## Reference and history

The [platform reference](platform.md) describes current behavior. The [end-to-end QA record](end-to-end-qa.md) lists the dates and environments of specific checks. [Feature research](feature-research.md) records earlier proposals.

## Documentation assets

Use the [GradeLLM logo](assets/branding/mark.png) and review the [gallery instructions](tour.md#refresh-these-screenshots) before publishing images from a practice workspace.

- [Illustrations](assets/illustrations/) and [animations](assets/animations/) show grading, rubric weights and integration routes.
- [Screenshots](assets/screenshots/) follow one practice class through the console.
- [Kubernetes service map](assets/diagrams/grade-system.svg), [Docker deployment](assets/diagrams/deployment.png), [grading pipeline](assets/diagrams/pipeline.png) and [score calculation](assets/diagrams/scoring.png) describe the running services and scoring rules.

## Edit a guide

Draft a page in `docs/drafts/` or use the suffix `.draft.md`. Move the finished page into `docs/`, give it a permanent filename and link it from this index. Keep the matching [console guide](../frontend/src/app/docs/) in sync.

Check the page links, section anchors and images in the rendered Markdown. For console changes, [refresh the guide index and check the mobile outline](../frontend/README.md#update-a-guide). See the [contributor guide](../CONTRIBUTING.md#local-files) for scratch scripts and build output.

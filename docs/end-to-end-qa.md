# GradeLLM end-to-end QA

## December 13, 2026

### Online grading and review

These checks used generated coursework and live OpenRouter calls in a disposable OpenSandbox workspace. The Docker preview kept its own database and model settings. The live exercises selected the online models explicitly and checked for fresh responses.

| Exercise | Result |
| --- | --- |
| [Import, grade and export](../frontend/e2e/online-grading.spec.ts) | Previewed and applied imports for two learners, one assignment and two Markdown submissions. The rubric gave five points each for a distance in metres and a time in seconds. Meta Muse Ember scored the complete report 10/10 and the report missing a time unit 5/10. Submitting each grading request twice returned the same run ID. Verified the submitted files, criterion grades and reports in JSON, CSV and PDF. |
| [Review a released score](../backend/tests/test_review_totals.py) | Created a written question in Chromium. The online judge gave 10/10 with no execution requirement. Released the result, corrected it to 8/10 and verified that the revised grade and report were private. A separate student access check covered withdrawal, release and staff-only notes. |
| [Two-model panel](../backend/tests/test_live_openrouter.py) | Meta Muse Ember and NVIDIA Nemotron each judged three criteria. The six uncached responses produced 83.19/100. A separate test with one unavailable judge held the result until review. A fresh call replaced the earlier verdict and retired the incomplete-panel warning. |
| [File inspection](../backend/tests/test_live_openrouter.py) | The preview extracted distance from a PDF and elapsed time from Python source. The online judge awarded both five-point checks. Inspection requires `rubric.read` and judging requires `run.execute`. |
| [Agent tools](../backend/tests/test_live_agent_team.py) | Four separate LangGraph runs used Nemotron with either the Units skill or Report inspector plugin. Each invoked its assigned tool. They scored 12.5, 25, 12.5 and 0 out of 25. The four uncached runs recorded 27,468 tokens and remained in review. |
| Sharing | Two released scores appeared on a practice scoreboard. Seven browser checks covered public and personal access, row ranking, and invalid links. |
| [Route scan](../frontend/e2e/route-scan.spec.ts) | Checked all 85 page routes at 1,280 and 375 pixels, including the public board and the personal results page. Checked 83 guide destinations. The final Chromium run reported no missing anchors, broken images, HTTP errors, uncaught page errors or page-width overflow. |
| Regression checks | 439 selected backend checks passed on PostgreSQL 17, including concurrent submissions and owner changes. The production build, TypeScript, lint and 197 frontend tests passed. The regression suite includes isolated failure cases. Only the live cases above establish provider behavior. |

![A full-credit motion report with both units identified in the judge’s explanation](assets/screenshots/online-verdict.jpg)

#### Repeat the online checks

Use a disposable workspace with outbound notifications disconnected. The tests create learners and coursework, and the optional review step releases a practice score. Keep the OpenRouter credential on the server. Use a workspace service key in the browser checks. Model requests may consume quota or incur charges.

1. Run the backend checks in a test container with `GRADELLM_LIVE_TESTS=1` and `OPENROUTER_API_KEY` supplied through the environment. Select the tests below to limit live calls to the two models used here.
2. For the browser suite, start the web and API services and enable a grading worker. Set the workspace’s only default judge to `or-ling-free` and confirm its installed model is `meta/muse-ember-1.1:free`. Set `E2E_BASE_URL`, `GRADELLM_E2E_KEY` and `GRADELLM_E2E_TENANT` in the browser container. Set `GRADELLM_E2E_REVIEW=1` to include release and correction.
3. From the frontend source checkout, run the route scan with a populated workspace and temporary share links. Set `GRADELLM_E2E_BOARD_TOKEN` and `GRADELLM_E2E_PARTICIPANT_TOKEN`. Revoke the links and workspace key after the checks.

```sh
# In the backend test container
python -m pytest -o addopts='' -m live tests/test_live_agent_team.py \
  tests/test_live_openrouter.py::test_a_full_run_grades_against_a_live_panel \
  tests/test_live_openrouter.py::test_live_partial_panel_requires_review_and_recovers \
  tests/test_live_openrouter.py::test_live_pdf_and_source_are_graded_together

# In the browser test container
GRADELLM_LIVE_TESTS=1 npx playwright test --workers=1 --trace off e2e/online-grading.spec.ts
GRADELLM_E2E_SCAN=1 npx playwright test --workers=1 --trace off e2e/route-scan.spec.ts
```

These checks do not establish production capacity, exercise each third-party account, or certify a native Kubernetes or OpenSandbox runner. The agent exercises used isolated sessions inside the test environment.

### Earlier Docker and regression checks

The practice runs below used generated coursework. The local preview retained the assignments and grades for inspection. Test accounts were disabled after the access checks.

| Exercise | Result |
| --- | --- |
| Backend on PostgreSQL | 3,481 standard tests passed. The standard command excludes 41 live cases. Three of those ran separately against MinIO. |
| [MinIO intake and storage](minio.md#verify-intake-grading-and-download) | Three live storage tests passed. They covered a folder with a nested UTF-8 filename, repeated sync, bulk import, signed download, multipart upload, a private reviewer copy and denied cross-workspace access. The reviewer-copy test uses a scripted model. |
| [MinIO browser workflow](../frontend/e2e/s3-intake.spec.ts) | Chromium connected a read-only source, checked and imported a folder, followed a queued heuristic grade and verified a ZIP from a second MinIO server. |
| [Docker grading](../frontend/e2e/grading-roundtrip.spec.ts) | One saved question worked on two attempts. A separate two-solution import produced 2/2 and 1/2 passing tests and totals of 8.82 and 4.75 out of 10. The browser verified the judge, test evidence, comparison and exports. |
| [Student submissions](../frontend/e2e/student-submission.spec.ts) | A file and notes arrived in one attempt. The next submission hit the attempt limit. In a separate assignment a grade stayed private for at least one minute, then showed one 10-point late deduction and 90%. |
| [MinIO cohort](../infra/load/cohort.py) | One administrative identity submitted 500 files for 100 learners with two requests in parallel. All 100 runs completed. We checked 3,800 evidence records, 100 JSON reports, 200 CSV criterion rows and a PDF. This worker had no OCR. |
| [Separate sign-ins](../infra/load/student_sessions.py) | 20 students and one instructor signed in. All 20 released reports matched. The API denied 60 cross-student requests, 40 reads before release and 40 attempts to grade or release as a student. |
| Web console | The production build, lint and 178 component and unit tests passed. 284 Chromium cases passed without retries on the isolated API. Four additional cases ran with a real Docker runner and one with the two MinIO servers. All 289 browser cases passed across the environments. Eight targeted Firefox checks covered motion, keyboard use, navigation, theme persistence and the public examples at phone and desktop widths. |
| Python SDK | 53 tests passed. Both distribution formats passed package validation. The wheel installed and imported in a clean environment. |

### Final preview check

The development server restarted under memory pressure while compiling routes. That test used a prebuilt frontend in a separate Compose overlay. We checked it on a temporary port before replacing the frontend on port 3100. The other six services stayed in place. Both health routes reported a working database, cache, broker and object store.

The final change delayed activation of the illustrated controls until their event handlers were ready. After rebuilding, 40 Chromium checks and eight Firefox checks passed, including keyboard inspection, motion preferences and the public pages. Five local Chromium checks passed after the switch, including the saved question and the passing and failing Python solutions. These are repeat checks included in the coverage above.

**Reading these results.** The Docker exercise ran trusted Python examples on a sandbox worker. OpenSandbox hosted the isolated test environment. Some regression cases deliberately simulate errors or third-party responses. The volume exercise measures a small class with limited concurrency. It cannot predict capacity for a million active users. Before opening a live course, [check the deployment](deployment.md#verify-a-release), test the selected sandbox and each provider with its own credentials, and rehearse restore and rollback. This pass did not exercise a native OpenSandbox control plane, a live Kubernetes cluster, a mail relay, or every external connector. See the [December 12 agent results](#openrouter-tool-calls) for the separate model-backed exercise.

### Repository and deployment checks

After the documentation reorganization, a separate OpenSandbox run passed
102 image, deployment and observability tests with Helm 3.16.3 and Kustomize
5.5.0. The chart passed lint and the production overlay rendered 17 resources.
Django reported no system errors or pending model migrations. All 53 Python
SDK tests passed.

The local Docker preview served the five updated guide images byte for byte.
All nine Compose combinations passed configuration validation. Regenerating the
pipeline, scoring and deployment diagrams reproduced the checked-in PNGs.
These checks covered the repository and preview. They did not deploy a cluster,
send coursework to a model or publish an image.

## December 12, 2026

All examples use generated coursework. Grades stayed in practice workspaces. A learner record, an authenticated user session and a simultaneous request measure different things.

| Environment and scenario | Observed result |
| --- | --- |
| Local Docker preview, two imported Python submissions and four files | Browser sign-in, rubric, instructor tests in Docker, offline judge, comparison and exports passed. Two tests passed for one solution and one failed for the other. Totals were 8.82 and 4.75 out of 10. The browser also checked a separate instructor-created question and reused the saved suite. |
| Local Docker preview, 12 learners | 60 files covering PDF, DOCX, PNG, CSV and Markdown. Tesseract inspected the 12 images. The runs produced 511 evidence records and 24 exported criterion rows. |
| Isolated pilot, 100 learners | One API identity submitted 500 files at concurrency three. All 100 runs completed, with 3,800 evidence records, 100 JSON reports and 200 CSV criterion rows. This environment lacked OCR. |
| Separate student sessions | 20 students and one instructor signed in. All 20 reports were verified after release. The API denied 60 cross-student requests, 40 requests for unreleased grades and 40 attempts to grade or release as a student. The harness disabled the 21 accounts. |
| Python SDK | The [documented example](http://localhost:3100/docs/api-workflow) saved the rubric, assignment and submission. Replaying both writes with the original request ID returned the same submission and run. The offline result was 2.5/5, held for review. |
| Individual gradebook destinations | All 14 fixed-recipient connectors checked both the learner and assignment before sending. The two-learner Sakai delivery test intercepted the transport. A separate browser check created, reopened and edited a paused mapping without sending a grade. |

### OpenRouter tool calls

The [recorded examples](http://localhost:3100/docs/agents#live-example) show four real OpenRouter judgments by two focused reviewer profiles using `nvidia/nemotron-3.5-lightning:free`. They used one custom skill or one inspection plugin per submission. The six recorded tool calls produced the expected measurement findings. For the single 25-point criterion, the four scores were 12.5, 25, 12.5 and 0. Two investigations reached their ten-turn limit before a summary. Three complete grading runs required human review and one finished as completed. These four answers measure tool use on a simple rule. They cannot establish that the model is calibrated for another course.

The tests ran inside an isolated OpenSandbox instance using GradeLLM’s local file adapter on generated text only. They did not exercise the native OpenSandbox or Kubernetes driver against a live control plane. The local preview uses a separate offline judge. An unauthenticated local request to OpenRouter received HTTP 403, so no model credential was installed in the preview.

To repeat in a disposable, isolated **test** environment with the backend development dependencies, inject `OPENROUTER_API_KEY` through the secret store. This sends generated file content to a third party and may incur cost. Set `GRADELLM_LIVE_AGENT_MODEL` to an available tool-capable OpenRouter model ID if the example is unavailable. The deployed agent setting instead uses `GRADELLM_AGENT_MODEL=openrouter:provider/model`.

```sh
cd backend
GRADELLM_LIVE_TESTS=1 pytest -o addopts='' -m live -q -s tests/test_live_agent_team.py
```

For the separate record-volume and authentication exercises, read the setup notes in [cohort.py](../infra/load/cohort.py) and [student_sessions.py](../infra/load/student_sessions.py). Keep them on a disposable instance with the outbound connectors disabled.

### Deployment checks

PostgreSQL passed 3,377 backend tests with 38 opt-in live cases deselected. The new workspace bootstrap command passed 20 additional tests. The frontend passed 176 unit tests. Terraform and OpenTofu validated the same module without creating resources. Helm passed lint and the Ansible playbook passed syntax checking. A render or validation cannot verify a live cluster, mail relay, restore or external integration. Use the [deployment guide](deployment.md) and [release checks](http://localhost:3100/docs/release) with your own provider accounts before opening access.

## December 11, 2026

Verified in the Cloud workspace on December 11, 2026. The grading path used Django, PostgreSQL, Redis, Celery, a Docker sandbox, LangGraph, and a private LiteLLM Proxy backed by OpenRouter. Browser tests exercised the production Next.js build.

## Grading journeys

| Scenario | Observed result |
| --- | --- |
| A Python queue implementation, its unit test and design notes | The isolated agent and two proxy judges produced a grade of 77.45/100 in 7m 28s. The run retained 61 evidence records. |
| A second queue implementation in a new organization | The isolated agent and two proxy judges produced 100/100 in 5m 45s. The run retained 51 evidence records, including the agent transcript and both panel verdicts. |
| A fresh queued submission with PostgreSQL agent checkpoints | The worker recorded the executed unit test, 36 agent tool calls in Docker and citations from both proxy judges. The grade was 100/100 in 4m 7s, with 54 evidence records. Both deployed acceptance tests passed together in 4m 8s. |
| An authenticated Telegram text delivery, replayed once | The incoming webhook created one submission and one queued run. The completed grade was 83.86/100 with 19 evidence records. The delivery was generated locally with the connector’s secret-token header. |
| Student upload and instructor release | A student uploaded a design memo through multipart HTTP. The instructor queued grading and released the result. The student’s grade request returned 404 while held and 200 after release. The student also received 404 for a separate submission’s grade. |
| Password recovery by SMTP | A production-settings API delivered a reset email to a local SMTP receiver. The link pointed to the configured console, changed the password once and returned 400 on reuse. Login with the new password returned 200. |
| An organization’s team-scoped virtual key | An allowed proxy call recorded 3,698 tokens and one call against the named team. A judge outside the key’s model group was refused with HTTP 403. |
| The same judge request in two organizations | The first organization used 3,217 tokens on its first call. A repeat returned from cache in 40 ms and used zero tokens. The second organization made its own upstream call and used 2,752 tokens. |
| Five documents in one request | Both proxy judges found the named job table in the PDF text layer, DOCX, slides, workbook and CSV. Both awarded the expected 10/10. |
| Shared S3-compatible asset storage | Two organizations uploaded the same PDF over HTTP. VersityGW stored two tenant-prefixed objects that each matched the original 1,408 bytes. A separate Celery worker loaded the PDF over S3, recorded its page count and text layer, and produced a grade with five evidence records. |
| A PNG, a spoken passphrase and a two-second video | Native image inference recognized the red rectangle. An English Vosk transcript contained “green apple.” A sampled video frame showed solid blue. All three received the expected 10/10. |
| Design and engineering formats | Both judges cited evidence from an OBJ mesh, STEP file, Figma JSON export, Android package and repository archive. A second panel evaluated a notebook, HTML, YAML and Python source. Package and design checks used structural evidence. |

The configured upstream required a minimum account balance of $0.50 for native audio and $1 for native video. The sampled recordings used local extraction. The console identifies the method used and the included evidence.

## Failed submission, correction and regrade

A student uploaded a queue implementation whose first delivery worked but whose replay overwrote the original value. A second upload fixed that defect. Each submission contained two pytest functions and no test configuration file. The assignment gave equal weight to the sandbox result and a panel of two upstream models called through LiteLLM.

| Run | Docker | Judge 1 | Judge 2 | Grade | New tokens | Grading time |
| --- | --- | --- | --- | --- | --- | --- |
| First attempt | 1 passed, 1 failed | 50/100 | 50/100 | 50/100 | 5,670 | 88 s |
| Corrected attempt | 2 passed | 100/100 | 100/100 | 100/100 | 4,137 | 46 s |
| Regrade of the correction | Cached | Cached | Cached | 100/100 | 0 | Under 1 s |

Both original grades remained visible with their own evidence after release. Two concurrent release requests for each original grade produced one HTTP 200, one HTTP 409 and one release audit entry. The cached regrade stayed unpublished. Every replayed evidence row reported a cache hit, zero new tokens and zero new cost. The Python SDK retrieved the grades, reports and evidence timelines through the console proxy in a separate live run. The evidence API and exports also report zero new usage on replays written by older workers.

Four simultaneous uploads from one learner to a two-attempt assignment produced exactly two accepted submissions, numbered 1 and 2. The other requests received HTTP 409. A 15-minute cooldown returned HTTP 429 with a 900-second retry time. A rule against resubmission after release applied only to the learner whose grade had been released. With an execution-only rubric, a submission containing only a skipped test produced no pass ratio and stayed in the review queue.

In Chromium a student uploaded a PNG with a design note at `notes/design.md`. The receipt confirmed both files and the attempt number. A second upload displayed the assignment limit. An axe scan of the open learner form found zero violations for the configured WCAG A and AA rules.

A separate live assignment exercised automated release. Its student submitted a passing test 30 hours after the deadline. The assignment allowed 12 hours of grace and charged 10% per day. The worker deducted 10 points, held the resulting 90/100 for a minute and published it once. PostgreSQL recorded 60.03 seconds between grade creation and release.

After release, Chromium displayed the score, signed deduction and feedback using a student account. The learner view uses the released summary while staff can inspect the grading breakdown.

Past grading errors require an explicit regrade. Instructors can inspect the new evidence before releasing a correction.

## Worker loss and redelivery

A private Celery queue used two worker processes, PostgreSQL and Redis. Before the fix, stopping the worker after it committed the first judgment produced four step records for a two-criterion rubric. The replacement repeated the first criterion and reset the start time.

| Interruption tested after the fix | Observed result |
| --- | --- |
| First panel committed, second delivery queued, original worker killed | Two live LiteLLM judges graded both criteria. The grade was 100/100. Four spend records reconciled to 10,442 tokens. Both steps took one attempt, all three original evidence IDs survived, and the release audit contained one entry. |
| Second step marked running, before its worker started grading | A deterministic judge finished the interrupted step on attempt two. The first step retained its original evidence and attempt count. Release occurred once. |
| Terminal grade committed, before the worker published its release task | Redelivery picked up the pending release. Both original steps retained one attempt and the release audit contained one entry. |

The three scenarios preserved the original run start time. Regression tests also exercise a failed broker publish, review notification deduplication, an interrupted database operation, and the attempt limit.

In a separate check, a completed grade had a pending release and no queue message. The database-backed Celery Beat scheduler picked it up at the next minute boundary. The worker released it after 49.94 seconds, with one release audit and one grading attempt.

## Initial queue delivery

Tested with a separate PostgreSQL database, API and production console build while their Redis grading broker was offline. The cache and database remained available. Before the fix, a new run returned HTTP 500 and left a pending database row without a task ID.

| Scenario | Observed result |
| --- | --- |
| New run, replay and auto-graded upload with broker offline | The API returned 202, 202 and 201. All three requests retained their task IDs and placement queues. |
| Cancellation during the outage | The API returned 200. The cancelled request produced no steps or grade after recovery. |
| Broker, worker and Beat started | The three outstanding requests completed on their original run IDs. Each produced one release audit. |
| Upload through Chromium during the outage | The console received the saved upload receipt in 319 ms, opened the run page, and explained that dispatch was pending. Axe found zero WCAG A/AA violations covered by the scan. The same page showed the score after recovery. |

Regression tests exercise transaction rollback, virtual-key attribution, concurrent dispatchers and loss of the broker acknowledgement after it accepted a message.

The outage was repeated with the worker and scheduler already running. A new run returned 202 in 114 ms. When Redis returned, both processes reconnected without a restart. The three active requests each produced one grade release, and the cancelled request produced no grade. The specific pending run from the pre-fix reproduction also completed on its original ID after an explicit operator dispatch.

On the upgraded Cloud service, a new software-design submission went through the Docker-backed LangGraph agent and two LiteLLM judges in 2m 51s. The submitted unit test passed in the sandbox. Both panel judgments cited evidence, and the grade was 100/100 across 15 steps, 51 evidence records and 43,781 tokens.

After updating the API, PDF and image libraries, a fresh submission completed the same 15-step path in 4m 12s, with a 100/100 grade, 52 evidence records and 34,293 tokens. The Python SDK also released a disposable cohort grade with an audit reason, read the held review queue and retrieved the report through the production web proxy.

Chromium opened that grade and used the keyboard to move through the breakdown, evidence, judge arena and feedback. All eight view and theme combinations passed the automated accessibility scan.

## Organization limits during grading

The production console proxy returned 429 for both a new run and a replay after a disposable organization reached its daily budget. It still accepted a submission upload with HTTP 201 and reported that grading was held. The replay endpoint refused a run when the organization had no grading capacity. After capacity was restored, the worker completed the replay and preserved its link to the original grade. A PostgreSQL concurrency test also submitted two requests for the last available slot and verified that exactly one run was admitted.

## Judge calibration and responsiveness

Two upstream models scored three synthetic software-design answers twice against an explicit mark scheme. Across 12 verdicts, all matched the reference scores of 0, 5 and 10, and all cited evidence. Median latency was 7.89 seconds, p95 was 17.65 seconds, and the providers reported 28,037 tokens and zero cost. This measures agreement with these three anchors. Human-scored submissions from the intended courses are needed to measure agreement with instructors.

An independent pass through GradeLLM and the deployed LiteLLM Proxy generated six fresh verdicts for the same three reference scores. All six matched and cited evidence. The three panel requests took 11.5, 18.7 and 56.9 seconds end to end and used 16,197 tokens in total.

An authenticated load check issued 200 reads across five API routes with eight clients. All 200 returned HTTP 200. Median latency was 95 ms and p95 was 151.4 ms. Grading throughput at institutional scale needs a separate workload test.

## Deployment coverage

The full Helm profile rendered 38 resources and all 38 passed Kubernetes or CRD schema validation. The default and minimal profiles also rendered, and each container in all three profiles had unique environment variable names. The pinned LiteLLM container answered readiness and liveness probes under a non-root user with a read-only root filesystem, dropped capabilities and a writable temporary directory. The Compose overlay validated with both service credentials sourced from the environment.

A production-settings Gunicorn process served Prometheus metrics over the chart's private listener. On the application listener, readiness returned 200 and the metrics path returned 404. On the metrics listener, the scrape returned 200 and application routes returned 404. A Celery scrape included all seven queue depths. A multiprocess test confirmed that the worker exports counters written by a separate child process.

Two agent investigations used PostgreSQL checkpoint storage with the same requested thread name in different organizations. PostgreSQL retained ten checkpoints in two distinct threads. The saver closed every database connection it opened for this test.

| Automated verification | Result |
| --- | --- |
| Backend suite against PostgreSQL | 2,593 passed, 34 live cases deselected, 39 warnings |
| Python SDK suite | 49 passed |
| Frontend unit suite | 117 passed |
| Chromium against the production frontend | 147 previously verified cases plus two completed-report journeys passed across runs with seeded staff and disposable learner accounts |
| Frontend build checks | Production build, TypeScript and lint passed |
| Backend build checks | Ruff lint and formatting passed for 390 files. Django reported no missing migrations. |

The last staff-console run passed 142 cases and skipped three. Two onboarding cases had already passed before the repeated checks reached the configured rate limit. The test-suite authoring case passed separately against a named assignment. Both learner browser journeys passed together, including the timed release and the axe scan.

After the queue recovery changes, all 40 accessibility cases passed in Chromium across two runs, including both themes on the shared board and individual result pages. Both learner journeys passed again against the restarted API and worker. The learner uploaded two assets and saw the attempt limit. A separate sandbox-graded submission displayed 90% and one late deduction after the release window.

Regression coverage includes all seven organization roles, tenant switching and cached state, scoped service and virtual keys, grade visibility, cache invalidation, integration polling and duplicate delivery. Keyboard journeys and axe checks cover public and authenticated routes, two themes, mobile navigation, dialogs and shared results.

Staging Kubernetes scheduling, autoscaling and resource enforcement, external LMS accounts, production mail delivery, assistive-technology user sessions and course-specific human calibration remain deployment-level checks. The Cloud Docker daemon lacks cgroup enforcement. The connector catalogue contains 141 definitions and the live acceptance scenarios exercised a subset.

During an in-place reload of the single Cloud API instance, one console health request returned 502. Subsequent checks returned 200 on both the API and console. Continuous availability through Kubernetes rolling updates remains a staging check.

See [the operator guide](operations.md) for setup and the deployed acceptance command.

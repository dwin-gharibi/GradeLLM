# Operations

Runbooks, SLOs and the procedures that go with them. Each alert in
`infra/observability/alerts.yaml` links to a section here by anchor.

---

## Service level objectives

| Objective | Target | Measured by |
|---|---|---|
| API availability | 99.9% of requests non-5xx, monthly | `gradellm_http_requests_total` |
| API latency | p95 < 500 ms on reads | `gradellm_http_request_duration_seconds` |
| Grading latency | p95 < 5 min from submission to grade | `gradellm_run_duration_seconds` |
| Grading correctness | < 0.1% of released grades later overridden by more than 5 points | `ScoreOverride` rows |
| Automation | > 70% of grades released without a human | `gradellm_escalations_total` / `gradellm_runs_total` |

The last two are the ones that matter and the ones nobody thinks to set. A
platform that is fast and available while quietly producing grades instructors
keep correcting is failing at its job, and no infrastructure metric says so.

---

## Runbooks

### API error rate

`GradeLLMApiErrorRateHigh` — more than 2% of requests are 5xx.

1. `kubectl logs -l app.kubernetes.io/component=api --tail=200 | grep '"level":"error"'`.
   Logs are JSON; every line carries `request_id`, and the same id is on the
   response header the reporter can quote.
2. Check `/api/v1/health/ready/` on a pod directly. If `database` or `cache` is
   failing, this is a dependency problem — go to that dependency's runbook.
   Readiness failing drains pods without killing them, so the fleet recovers by
   itself when the dependency does.
3. If readiness is fine, the errors are application-level. Group by `route`:
   `sum by (route) (rate(gradellm_http_requests_total{status=~"5.."}[5m]))`.

### API latency

`GradeLLMApiLatencyHigh` — p95 above 2 s.

1. Check whether it is load or a single slow route:
   `histogram_quantile(0.95, sum by (route, le) (rate(gradellm_http_request_duration_seconds_bucket[5m])))`.
2. If it is `/analytics/`, that endpoint recomputes per request and is the
   first thing to cache — see `docs/capacity.md`.
3. If it is broad, check `gradellm_http_requests_in_flight` against the pod
   count. 4 workers × 4 threads is 16 concurrent slots per pod; sustained
   in-flight above that means the HPA is behind.

### Queue backlog

`GradeLLMGradingBacklogGrowing` — depth above 500 and still climbing after
20 minutes.

Depth alone is not a problem: a deadline spike is the expected shape. Depth
that is not draining means consumers cannot keep up.

1. `gradellm_queue_depth` by queue tells you which pool. `evaluation` is the
   usual one.
2. Check whether workers are alive and consuming:
   `sum by (worker) (rate(gradellm_step_outcomes_total[5m]))`. Zero with a
   growing queue means workers are wedged — the liveness probe pings each
   worker over the control channel, so a wedged pod should already be
   restarting; if it is not, the probe is the thing to check.
3. If workers are consuming but slowly, look at
   `gradellm_judge_latency_seconds`. A provider slowdown is the common cause,
   and the answer is worker concurrency, not more CPU.
4. Scale: `kubectl scale deploy/<release>-worker-evaluation --replicas=N`, or
   enable KEDA (`worker.autoscaling.keda.enabled=true`) so queue depth drives
   it. Do not scale on CPU — a worker blocked on a provider uses none.

### Failed runs

`GradeLLMRunsFailing` — more than 5% of runs failing outright.

1. `EvaluationRun.objects.filter(status="failed").values_list("error", flat=True)[:20]`
   groups quickly by exception type.
2. A single worker failing does *not* fail a run — it records ERROR evidence at
   weight 0 and costs confidence. A run that fails outright is an orchestration
   problem: a missing rubric, a broken plan, or the database.
3. Use `POST /api/v1/runs/{id}/replay/` to repeat a run. Replay and requeue
   check the reviewed assignment, submission attempt and selected tests again.
   If any have changed, open **Grade work**, review the current files and
   grading plan, and start a new run. Rejudging uses existing evidence and
   also requires the same reviewed assignment and attempt.

### Confidence collapse

`GradeLLMConfidenceCollapsed` — median confidence below 0.6.

**This is the most important alert in the file and the least obvious.** A
provider outage or a sandbox that stopped starting fails *no* run. Grades keep
being produced, they are simply produced on much thinner evidence, and every
other signal looks healthy.

1. `curl /api/v1/capabilities/` — it reports which judges have credentials and
   which sandbox providers are available. A judge that lost its key is listed
   as unavailable and silently excluded from every panel.
2. Check a recent grade's `review_reasons`. The calibrator names the gap
   specifically: *"no execution evidence was produced, and this criterion
   weights it at 55%"* points straight at the sandbox.
3. `sum by (modality) (rate(gradellm_evidence_written_total[15m]))` — a
   modality that dropped to zero is the answer.
4. Grades released during the window are suspect. They are not wrong, but they
   were graded on less than the rubric asked for. Consider replaying them once
   the cause is fixed; the manifest makes that exact.

### Escalation rate

`GradeLLMEscalationRateHigh` — more than 40% of grades held for a human.

1. Break down by cause: `sum by (reason) (rate(gradellm_escalations_total[1h]))`.
2. `missing_execution_evidence` means a rubric weights a modality this
   deployment cannot produce. Either enable it (usually the sandbox) or
   reweight the rubric — a new rubric version, since a used rubric is frozen.
3. `judge_disagreement` means the panel genuinely disagrees, which is the
   system working. If it is persistent on one criterion, the criterion is
   probably ambiguous — that is a teaching signal, and the assignment page
   surfaces it.

### Judge unavailable

`GradeLLMJudgeUnavailable` — a judge refusing a quarter of requests.

1. `outcome` separates the three cases that look alike: `unavailable` is a rate
   limit or outage, `error` is a refusal or a bad response, `crash` is a bug.
2. Rate limits are routine on free tiers and are handled: the judge is dropped
   from the panel and the run records why. If a paid judge is rate limiting,
   reduce worker concurrency for the evaluation pool rather than retrying
   harder.
3. A judge with no credentials is *not* this alert — it never gets invoked.
   `/api/v1/capabilities/` is where that shows.

### Gateway failover

`GradeLLMGatewayFailoverHigh` / `GradeLLMGatewayDeploymentCoolingDown` — a model
group is being served by its fallbacks.

This is the gateway doing its job, and it still needs attention: grades are
being produced by a different model from the one the rubric was calibrated
against, and the report says so on every verdict.

1. `python manage.py gateway_health` (or `GET /api/v1/gateway/health/`) names
   the deployment, whether its credential is present, whether it is in cooldown
   or quarantined, its recent success rate and p95, and the last error it
   returned. That last line is usually the whole diagnosis.
2. `credential_present: false` means the environment variable named in the same
   row is unset in the worker — not a provider problem.
3. `quarantined: auth` means the provider refused the credential. Nothing
   retries it until the entry ages out; after fixing the secret,
   `python manage.py gateway_health --clear <group>/<deployment>` puts it back
   in rotation immediately.
4. Sustained rate limits on a paid deployment mean the account's quota is the
   limit, not the model: lower the evaluation pool's concurrency rather than
   raising the gateway's retry counts, which only moves the queue.
5. `GRADELLM["MODEL_GROUPS"]` in settings is where the order, the strategy and
   the per-group policy live; a tenant can override a group whole through
   `Tenant.settings["model_groups"]`.

### Cache hit rate

`GradeLLMCacheHitRateCollapsed` — below 20% for two hours.

The step cache is the main cost lever. A collapse is nearly always deliberate
and forgotten: a rubric edit, a worker version bump, or a config change
invalidates it wholesale, and the first visible sign is the bill.

1. `sum by (worker) (rate(gradellm_step_cache_lookups_total{result="miss"}[1h]))`
   names the worker whose key changed.
2. If it was a worker version bump, the miss is correct and will recover as the
   new cache fills.
3. `python manage.py shell -c "from gradellm.evaluation.tasks import prune_step_cache; prune_step_cache()"`
   if the cache table has grown past its useful size.

### Spend

`GradeLLMSpendSpike` — above $50/hour.

1. `sum by (judge) (rate(gradellm_judge_cost_usd_total[1h]))` attributes it.
2. Per-tenant daily caps (`GRADELLM_TENANT_DAILY_BUDGET_USD`, or per tenant in
   `Tenant.settings`) hold runs rather than degrading them.
3. The usual cause is a rubric that opted every criterion into agentic
   judging. Agentic judging is off by default and per-criterion for exactly
   this reason.

---

## Procedures

### Deploying

```bash
helm upgrade --install gradellm infra/helm/gradellm \
  -n gradellm --create-namespace \
  --set image.digest=sha256:... \
  -f values.production.yaml
```

Migrations run in a pre-upgrade hook, so no replica ever serves traffic
against a schema it does not expect. The hook job is kept on failure — its
logs are the only record of why an upgrade stopped.

Pin `image.digest`, not a tag. With a moving tag, two pods of the same release
can run different code.

One migration shape needs a decision rather than a hook: an index added to a
table that is already large. `CREATE INDEX` holds a lock that blocks writes for
as long as the build takes, and on an evidence table in the tens of millions of
rows that is a write outage measured in minutes, inside a pre-upgrade hook that
nothing can serve around. Below a few million rows it is imperceptible and not
worth thinking about. Above that, build it by hand first and let the migration
find it already there:

```bash
psql "$DATABASE_URL" -c \
  "CREATE INDEX CONCURRENTLY IF NOT EXISTS <name> ON evidence (...);"
helm upgrade ... --set migrations.enabled=false
kubectl exec deploy/gradellm-api -- python manage.py migrate --fake <app> <number>
```

`CONCURRENTLY` cannot run inside a transaction, which is why it is a manual
step rather than something the migration does for you.

### Rolling back

```bash
helm rollback gradellm -n gradellm
```

Rolling back the application is safe. Rolling back *across a migration* is not,
and Helm will not undo one. Migrations here are additive by convention —
columns are added, backfilled and only dropped a release later — so the
previous image runs against the newer schema. If a migration is genuinely
destructive it must ship alone, with a tested reverse.

### Running submitted code

With the chart defaults, submitted code stays unexecuted and the run records which runtime evidence is missing. To enable Docker execution, provision dedicated, tainted runner and agent nodes with a Docker daemon, the grading sandbox image and enforced CPU, memory and process limits. Enable the socket mount for those pools.

```yaml
sandbox:
  provider: docker
  hostSocket:
    enabled: true
    groupId: 998  # use the group that owns the socket on your nodes
```

The daemon and workers must see the sandbox working directory at the same absolute path. The worker has access to the node daemon. Keep other workloads off these nodes. GradeLLM runs submissions as a non-root user in containers with networking disabled, dropped capabilities and a read-only root filesystem. A Kubernetes RuntimeClass applies to the worker pod. Configuring a runtime for its Docker child containers requires configuring the daemon on those nodes.

### Monitoring grading processes

The chart opens a separate internal Gunicorn socket for Prometheus on the configured metrics port. The API serves `/api/v1/metrics` on this socket and applies the configured peer network or bearer-token check. Workers serve `/metrics` on the worker metrics service. Each worker pod aggregates its child process counters using a shared writable metrics directory. With ServiceMonitor enabled, Prometheus discovers both services. The chart's NetworkPolicies admit scrape traffic from the `monitoring` namespace.

### Durable grading-agent checkpoints

To retain graph checkpoints in PostgreSQL, set `config.extraEnv.GRADELLM_AGENT_CHECKPOINTER` to `postgres` and add `GRADELLM_AGENT_CHECKPOINT_DSN` to the chart's existing secret. Provision a database or schema where the checkpoint user can create the LangGraph tables. The worker scopes checkpoint identifiers to the organization and run. A fresh investigation starts a new thread. The default checkpointer uses process memory.

### Recovering a grading worker

Use a direct PostgreSQL connection or a session-mode pool for grading workers. Each delivery holds a PostgreSQL advisory lock for its run across step transactions. PostgreSQL releases the lock when the worker disconnects. Transaction-mode poolers can change sessions between those transactions and are incompatible with this lock.

Celery redelivers a grading task after abrupt worker loss. The replacement reuses the run ID, plan, evidence, start time and committed step costs, including when the step cache is disabled. An interrupted step consumes an attempt. Once it exhausts its attempts, the worker records error evidence. If a remote model accepted a request immediately before the worker died, the provider may charge for that request again on retry.

Apply the evaluation migration before starting the new workers. The terminal grade and its pending release or review task commit together. Celery Beat checks for pending tasks every minute. Use this command from `backend/` to count grades with a pending task.

```sh
python manage.py shell -c 'from gradellm.evaluation.models import EvaluationRun; print(EvaluationRun.objects.filter(pending_followup__isnull=False).count())'
```

Run the recovery regression suite against the same PostgreSQL major version as the deployment with `pytest tests/test_worker_recovery.py tests/test_quotas.py`. The tests cover redelivery, concurrent workers, grading limits, broker failure and rollback during grade assembly.

### Grading requests during a broker outage

Apply migration `evaluation.0005_queued_grading_request` before updating the API, workers and Beat. Keep one Beat scheduler and a worker consuming the `default` queue. The API records the run, destination queue, task ID and any virtual-key attribution together. After commit it attempts delivery. If the broker is unavailable, the caller receives the saved run ID and `awaiting_dispatch: true`. The console follows that run until its grade is available. Reposting the request creates another run.

Every minute Beat schedules `gradellm.evaluation.tasks.dispatch_pending_runs`. Each invocation checks up to 100 saved requests, retains their original queue and task ID, and skips cancelled runs. Monitor the database backlog alongside Redis queue depths. From `backend/`, count waiting requests and find the oldest request with this command.

```sh
python manage.py shell -c 'from django.db.models import Count, Min; from gradellm.evaluation.models import EvaluationRun; print(EvaluationRun.objects.filter(pending_queue__isnull=False).aggregate(waiting=Count("pk"), oldest=Min("created_at")))'
```

For an incident that predates this migration, look up a specific run using its submission and request logs. Older pending rows also include runs prepared for synchronous grading. Once you confirm that a particular pending run was intended for a worker and has no task ID, call `dispatch_run(run)` from `gradellm.evaluation.services` to queue that existing run.

### Backup and restore

Postgres is the only durable state that matters; object storage holds
submissions and artifacts and should have its own lifecycle policy.

```bash
# Backup
pg_dump --format=custom --no-owner "$DATABASE_URL" > gradellm-$(date +%F).dump

# Restore into an empty database
pg_restore --no-owner --dbname="$DATABASE_URL" gradellm-2026-08-28.dump
```

Test the restore quarterly. An untested backup is a hypothesis.

`infra/ansible` installs a systemd timer that does this on single-host
deployments.

### Adding a tenant

```python
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key

tenant = Tenant.objects.create(slug="university", name="Example University")
_, key = issue_api_key(tenant=tenant, name="lms-integration", scopes=["*"])
```

The key is shown once. Per-tenant limits and budgets go in `Tenant.settings`:

```python
tenant.settings = {
    "limits": {"requests_per_minute": 120_000},
    "daily_budget_usd": 250.0,
}
```

### Retention

Evidence is the bulk of the data — roughly 68 rows per run. It is written
once, read by run, and never updated, which makes monthly range partitions on
`created_at` the natural shape at scale, with older partitions detached to cold
storage rather than deleted: a grade must remain explainable for as long as it
can be appealed, which is usually longer than anyone plans for.

---

## Security notes

- The API serves JSON only. The browsable API renderer is DRF's default and is
  turned off in production: it renders a form UI over every endpoint, needs
  static files nothing collects, and costs a full HTML render to anything that
  happens to send `Accept: text/html`. A browser now gets 406 and a JSON body
  saying so.
- The Django admin is not routed unless `DJANGO_ADMIN_ENABLED` says so. It is a
  second authentication surface for a system whose auth is API keys and JWT.
- Production refuses to start rather than starting wrong: no secret key, no
  allowed hosts, no database, no broker, no shared cache, no object storage and
  no CORS origins are each a startup error naming what to set. Every one of
  those was, at some point, a silent failure that looked like a working
  deployment.
- Student code runs in a container with `--network none`, all capabilities
  dropped, a read-only root filesystem and a non-root user. That isolation is
  enforced at the container level, not by the pod's NetworkPolicy — the pod
  running the sandbox also makes judge calls and therefore has egress.
- The sandbox environment is built from scratch rather than inherited, so
  process credentials are not visible inside it. There is a test asserting
  `ANTHROPIC_API_KEY` is absent.
- Rules are a declarative DSL, not Python. Rules arrive over the API and are
  shared between tenants; executing them as code would be a remote-code
  execution hole.
- `/api/v1/metrics` is unauthenticated because a scrape happens before any
  credential exists. Everything it exposes is aggregate by construction — no
  tenant, learner or run appears in a label — and the NetworkPolicy restricts
  who can reach the port.

## Verifying a release candidate

Run the backend suite against a test PostgreSQL database and a dedicated Redis database. PostgreSQL exercises row locking during concurrent changes to organization ownership. The access tests cover all seven organization roles. Team labels on virtual keys attribute spend within an organization.

```sh
cd backend
.venv/bin/pytest -rs
GRADELLM_LIVE_TESTS=1 .venv/bin/pytest -m live -k software_design_mark_scheme -s
```

The live software-design test requires `OPENROUTER_API_KEY`. It makes six fresh calls to the two configured free judges. Each judge scores a synchronous design, a durable job queue, and a durable queue with idempotent results against a fixed 10-point mark scheme. Each result includes the reference score, observed score, wall-clock latency, citations, tokens and reported cost. Compare instructor-reviewed submissions separately using the sample counts, bias and mean absolute error at `/api/v1/analytics/judges/`.

```sh
cd frontend
npm ci
npm run typecheck
npm test
npm run build
npm run e2e
```

Set `E2E_BASE_URL` to the test console. Set `GRADELLM_E2E_KEY` to a test service key for the seeded demo tenant. Set `GRADELLM_E2E_ASSIGNMENT` to a seeded assignment title for the test-suite authoring journey. The sharing tests use `GRADELLM_E2E_BOARD_TOKEN` and `GRADELLM_E2E_PARTICIPANT_TOKEN`. The organization-switch test uses a password-login user in two disposable organizations. Supply `GRADELLM_E2E_ORG_USER`, `GRADELLM_E2E_ORG_PASSWORD`, `GRADELLM_E2E_OWNER_ORG` and `GRADELLM_E2E_READER_ORG`. Give the user the owner and instructor roles respectively, use each slug as its organization's display name, and seed each with a connection labelled `Course connection for <slug>`.

The accessibility suite scans both color themes with axe and checks keyboard navigation, focus restoration and narrow-screen navigation. For a production release, also exercise the configured mail service, each enabled external integration and the deployed Kubernetes queues. Set `GRADELLM_CONSOLE_URL` to the public console URL for password activation and recovery links. The production mail backend defaults to SMTP. Configure its host, sender, TLS and credentials for that environment.

Set `GRADELLM_E2E_GRADED_RUN` to a completed run with panel judgments and feedback, `GRADELLM_E2E_TENANT` to its organization slug, and `GRADELLM_E2E_KEY` to a credential that can read the report. From `frontend/`, use `npx playwright test e2e/accessibility.spec.ts --grep 'a completed run'` to exercise all four report views in both themes.

## Grading through LiteLLM Proxy

The Compose overlay and the Helm chart run the same pinned LiteLLM version and model configuration. The proxy holds the OpenRouter credential. The API and workers authenticate to the private proxy and use two models for text criteria. The multimedia judge receives images and recordings. The LangGraph agent uses the proxy's text model and the runner's sandbox.

For Compose, set `OPENROUTER_API_KEY` and `LITELLM_MASTER_KEY` in the deployment secret store and run the following command.

```sh
docker compose -f docker-compose.yml -f docker-compose.litellm.yml up -d
```

For Kubernetes, provision a Secret named `gradellm-litellm` with those two keys and enable `litellm.enabled`. The included stateless proxy uses its master key for trusted GradeLLM workloads. Keep the proxy Service private. GradeLLM enforces tenant and virtual-key policies at its own API. Replace the two model aliases and update the agent model together when changing providers. Settings on an existing rubric or grader profile can explicitly select a different provider.

### Evidence from uploaded files

Judge anything accepts pasted text and up to eight uploaded files totalling 8 MiB. PDF text layers, DOCX and ODT paragraphs, slide text, workbook cells and formulas, source, and tabular data become evidence. The inspection response lists the workers and unavailable checks for each file. Archive, mobile, CAD, mesh and design workers supply format-specific structural evidence. A readable transcript, screenshot or export can supplement a proprietary format.

Use **Full recording** for a native audio or video verdict on a proxy model with the corresponding modality enabled. **Local sample** sends a speech transcript or video frames to the judge. It covers the first 30 seconds of speech, or at most eight frames spaced four seconds apart. The video sample supports visual criteria. The result identifies the evidence mode. Set `GRADELLM_MEDIA_MODE=sampled` on a worker to use that mode for queued submissions.

Local speech uses Vosk and FFmpeg. Install a model for the recording language under `/opt/vosk-models/<language>/` and set `GRADELLM_TRANSCRIPT_LANGUAGE` (default `en`). Mount that directory read-only on the API and grading workers. With Helm, `speechModelClaim` selects the pre-populated read-only claim. Models are provisioned before grading. Local video sampling requires FFmpeg.

### Repeating the deployed grading scenarios

The live tests create a rubric, assignment, submission and run in the tenant owning the supplied key. Use a disposable tenant with authoring and run permissions. Start the API, PostgreSQL, Redis, the sandbox worker and LiteLLM, then run from `backend/` with these environment variables set in the shell or secret store.

```sh
GRADELLM_LIVE_TESTS=1 GRADELLM_LIVE_BASE_URL=http://127.0.0.1:8000 \
  pytest -m live tests/test_live_litellm.py
```

`GRADELLM_E2E_KEY` supplies the tenant credential. The tests check a visual verdict and follow a software design submission from upload to its persisted grade, panel evidence and agent transcript. To recheck a run after a client disconnects, set `GRADELLM_LIVE_RUN_ID` to its run ID. The run can take several minutes. Provider rate limits and model availability affect elapsed time.

The resubmission acceptance test uses a disposable learner in the same organization as the test service key. Set `GRADELLM_E2E_STUDENT_TOKEN` to the learner's access token and `GRADELLM_E2E_TENANT` to the organization's slug. It creates an assignment, submits failing and corrected implementations, releases both grades and verifies the evidence and usage from a cached regrade.


The Chromium learner upload test uses the same three credentials. Set `E2E_BASE_URL` to the console and run `npm run e2e -- e2e/student-submission.spec.ts` from `frontend`. It checks a PNG upload, inline design notes, the receipt, the attempt limit and accessible form controls. A second scenario sets a one-minute release delay, submits a late test suite and verifies when the student can see the deduction. Allow up to five minutes with a Docker worker.

import { ArrowRight, Bot, Network, Route, Server } from "lucide-react";
import Link from "./guide-link";
import { GuideFigure } from "./screenshot";
import styles from "./system-map.module.css";
import SystemMap from "./system-map";

export default function SystemDesignGuide() {
  return (
    <>
      <h2 id="trace">Follow one attempt</h2>
      <p>
        A learner submits a Python solution and a README. The instructor grades
        both, fixes a mistake in the rubric and grades the same files again.
        There is one submission, two runs and a separate release decision for
        each result. Choose a stage below or open the{" "}
        <Link href="#kubernetes">Kubernetes service map</Link>.
      </p>
      <SystemMap />
      <h2 id="records">Find the record you need</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Question</th>
            <th scope="col">Where to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Which attempt did I review?</th>
            <td>
              Compare the attempt number and file hashes in{" "}
              <Link href="/submissions">Submissions</Link> with the{" "}
              <Link href="/docs/multipart#curl">upload receipt</Link>. A course
              integration can replace ungraded work under the same ID.
            </td>
          </tr>
          <tr>
            <th scope="row">Why is my run still pending?</th>
            <td>
              Find the run ID and check its{" "}
              <Link href="#queues">assigned queue</Link>. A plan with executable
              tests needs a runner even when a judge is available.
            </td>
          </tr>
          <tr>
            <th scope="row">Which grading rules were used?</th>
            <td>
              Use the run ID to inspect the manifest, pinned rubric, options and
              worker versions.{" "}
              <Link href="/docs/compare">Compare two runs</Link> to find
              changes.
            </td>
          </tr>
          <tr>
            <th scope="row">Did the test run?</th>
            <td>
              Read the step status and the recorded output. A registered worker
              in <Link href="/capabilities">Capabilities</Link> only tells you
              what the deployment supports.
            </td>
          </tr>
          <tr>
            <th scope="row">Who can see the result?</th>
            <td>
              Check the release time, review hold and{" "}
              <Link href="/docs/transfers#board-sharing">
                scoreboard visibility
              </Link>
              . Review the recipient list for each connected destination.
            </td>
          </tr>
          <tr>
            <th scope="row">Where is my export?</th>
            <td>
              Check the export job and the <code>exports</code> queue. Once the
              ZIP is ready, the API checks the download link and reads the
              archive from <Link href="#data">shared storage</Link>.
            </td>
          </tr>
        </tbody>
      </table>
      <h2 id="data">Separate permanent records from temporary state</h2>
      <p>
        PostgreSQL stores the class roster, assignments, rubric versions, runs,
        evidence and audit history. Original uploads live in shared media
        storage. Back up both together and restore a sample file by its hash
        before relying on a backup.
      </p>
      <p>
        Redis handles task dispatch, rate limits and short-lived cached reads.
        The dashboard can reuse a workspace snapshot for up to 30 seconds while
        refreshing. Check the individual run for a recent score correction or
        release. Never use the dashboard cache as a gradebook backup.
      </p>
      <h3>Storage across replicas</h3>
      <p>
        The default file backend uses <code>mediafiles</code>. Mount the same
        persistent data on the API and workers or connect them all to{" "}
        <Link href="/docs/minio">MinIO or another private S3 bucket</Link>.
        Setting <code>AWS_STORAGE_BUCKET_NAME</code> changes where every
        workspace looks for files.{" "}
        <Link href="/docs/minio#migrate">Copy and verify existing uploads</Link>{" "}
        before reopening the service.
      </p>
      <p>
        A runner checks the workspace, submission, paths and file hashes before
        preparing a working copy. A remote sandbox receives the files through
        its provider. It needs no bucket credentials. The export worker writes a
        separate ZIP for each job. A{" "}
        <Link href="/docs/minio#verify">full storage check</Link> follows a file
        through both paths.
      </p>

      <h2 id="redis">Separate Redis queues, results and caches</h2>
      <p>
        Docker Compose uses three logical databases on one Redis service. The
        Helm chart accepts separate URLs. Match the following assignments when
        you share an instance.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Setting</th>
            <th scope="col">Database</th>
            <th scope="col">What it holds</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>CELERY_BROKER_URL</code>
            </th>
            <td>0</td>
            <td>Pending tasks for workers to claim.</td>
          </tr>
          <tr>
            <th scope="row">
              <code>CELERY_RESULT_BACKEND</code>
            </th>
            <td>1</td>
            <td>
              Celery task results. Deployments that omit this setting use{" "}
              <code>django-db</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>REDIS_URL</code>
            </th>
            <td>2</td>
            <td>
              Django cache entries, rate limits, short-lived checks and cached
              model responses.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        The three databases share memory and eviction settings. Use separate
        services when queues need their own capacity. A cache flush can remove
        rate limits and in-flight diagnostics. Never flush a shared Redis
        instance to refresh a grade.
      </p>
      <h3>Why a repeated run can finish sooner</h3>
      <p>
        Some steps reuse prior outputs when their input fingerprints match.
        Model calls have a separate workspace-scoped cache. The defaults allow
        entries up to 128 KiB for seven days. Review{" "}
        <code>GRADELLM_ENABLE_STEP_CACHE</code>,{" "}
        <code>GRADELLM_ENABLE_MODEL_CACHE</code> and{" "}
        <code>GRADELLM_MODEL_CACHE_TTL_S</code> when planning retention or
        measuring performance. Test both a fresh attempt and a repeat.
      </p>

      <h3>When should two runs share evidence?</h3>
      <p>
        Use the same submission and edit just the criterion prompt. The changed
        grading instruction should produce a fresh judgment. A change to a point
        weight alone can reuse an observation because the score calculation
        applies the weight later.
      </p>
      <p>
        Execution evidence also depends on the provider and image. Named
        reviewer sandboxes and grants for remote sources can change
        independently of the files. GradeLLM keeps those agent results specific
        to a run. When comparing runs, check the assignments, tool grants,
        selected images and evidence timestamps before attributing the change to
        a model.
      </p>
      <h2 id="queues">Diagnose a queued run</h2>
      <p>
        One Celery worker handles the whole plan. Placement picks a queue based
        on the most demanding step. A panel that also needs executable tests
        waits for a runner even if a grading worker is free.
      </p>
      <table>
        <thead>
          <tr>
            <th>Queue</th>
            <th>Work</th>
            <th>Compose worker</th>
          </tr>
        </thead>
        <tbody>
          {[
            ["agent", "Interactive investigation", "worker-runner"],
            ["runner", "Executable tests", "worker-runner"],
            ["grader", "Judges without execution", "worker-grader"],
            ["evaluation", "Other analysis", "worker-evaluation"],
            ["integrations", "Connector jobs", "worker-general"],
            ["exports", "Archive generation", "worker-general"],
            ["default", "Other background jobs", "worker-general"],
          ].map(([q, job, worker]) => (
            <tr key={q}>
              <th scope="row">
                <code>{q}</code>
              </th>
              <td>{job}</td>
              <td>{worker}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Check the assigned queue, its oldest job and recent completions. If a
        job is running but progress stops, inspect the current step for model
        timeouts or unavailable sandboxes. A finished grade with a missing
        notification belongs in the{" "}
        <Link href="/docs/webhooks">delivery log</Link>.
      </p>
      <h2 id="routing">Route a model request</h2>
      <p>
        A rubric criterion can ask several judges for independent assessments.
        Each judge prepares its own request. The gateway can use the judge’s
        deployment directly or resolve a configured model group and alias.
        GradeLLM never adds the offline heuristic when a provider is
        unavailable. If only part of a panel responds, the grading run keeps the
        returned verdicts and flags the result for review. Open the judge arena
        to check the model, token usage and cache status before releasing the
        grade.
      </p>
      <div
        className={styles.route}
        role="group"
        aria-label="Example route through LiteLLM"
      >
        <div>
          <span>
            <Bot size={21} aria-hidden />
            <ArrowRight size={15} aria-hidden />
          </span>
          <strong>Judge</strong>
          <small>Prepares the prompt, evidence and response format.</small>
        </div>
        <div>
          <span>
            <Route size={21} aria-hidden />
            <ArrowRight size={15} aria-hidden />
          </span>
          <strong>GradeLLM gateway</strong>
          <small>Chooses a deployment using the group’s routing policy.</small>
        </div>
        <div>
          <span>
            <Network size={21} aria-hidden />
            <ArrowRight size={15} aria-hidden />
          </span>
          <strong>LiteLLM Proxy</strong>
          <small>Optional connection to a named model behind the proxy.</small>
        </div>
        <div>
          <span>
            <Server size={21} aria-hidden />
          </span>
          <strong>Model provider</strong>
          <small>Returns a response and any reported usage.</small>
        </div>
      </div>
      <p>
        Follow a request in the{" "}
        <Link href="/docs/gateway#models">Model gateway</Link>. Check the
        requested model, credentials, workspace limits and ledger. A completed
        request still needs a usable verdict. If the judge could not produce
        one, inspect the run evidence before retrying.
      </p>

      <h2 id="litellm">Connect LiteLLM Proxy</h2>
      <ol>
        <li>
          Enable the optional <code>docker-compose.litellm.yml</code> overlay or
          Helm’s <code>litellm.enabled</code> setting. The bundled proxy
          configuration maps two model names to OpenRouter. For another
          deployment, confirm its configured model names first.
        </li>
        <li>
          Set <code>LITELLM_BASE_URL</code> on the calling services. The Compose
          value is <code>http://litellm:4000/v1</code>. The transport appends{" "}
          <code>/chat/completions</code>. Provide the matching{" "}
          <code>LITELLM_API_KEY</code> through the deployment’s secret store.
          Keep upstream provider credentials at the proxy.
        </li>
        <li>
          Choose <code>litellm</code> for a model that accepts the required
          media, or <code>litellm-text</code> for text. To change the models,
          set <code>LITELLM_MODEL</code> and <code>LITELLM_TEXT_MODEL</code> to
          names published by that proxy. Check a short synthetic answer in{" "}
          <Link href="/judge">Judge anything</Link> before using learner work.
        </li>
      </ol>
      <aside>
        <strong>A zero cost needs context.</strong> The transport reads cost
        from the proxy’s <code>x-litellm-response-cost</code> header or{" "}
        <code>usage.cost</code>. If neither is supplied, the recorded amount
        defaults to zero. Check the provider’s usage records before assuming the
        request was free.
      </aside>
      <h2 id="trust">Trace access across service boundaries</h2>
      <ul>
        <li>
          The API authenticates callers and checks their workspace permissions.
          Use a separate <Link href="/docs/access">service identity</Link> for
          each integration.
        </li>
        <li>
          External judges can receive submission excerpts. Review provider
          settings before enabling them.{" "}
          <Link href="/docs/sandboxes#research">Public reference tools</Link>{" "}
          have separate grants and send queries or URLs to their providers.
        </li>
        <li>
          Test <Link href="/docs/integrations">outbound integrations</Link> with
          a practice course. Review event subscriptions and release policy
          before connecting a production gradebook.
        </li>
      </ul>
      <h2 id="isolation">Keep execution separate from the API</h2>
      <p>
        Keep student code on a trusted runner with an isolated sandbox. Only the
        runner should have access to a Docker daemon. Keep credentials and host
        paths out of submitted files. For remote reviewers, approve the
        connection for explicit workspace slugs and set CPU, memory, time and
        command limits on the <Link href="/docs/sandboxes">named sandbox</Link>.
      </p>
      <p>
        Run <strong>Check connection</strong> on the saved profile. It checks a
        disposable session with a test file. Then run a practice assignment to
        verify the reviewer’s actual tools, permissions and output.
      </p>
      <h2 id="kubernetes">Roll out on Kubernetes</h2>
      <p>
        The Helm Ingress sends <code>/</code> to Next.js and <code>/api</code>{" "}
        to Django. Follow the arrows from upload to release. Dashed lines show
        where the worker can use a <Link href="#isolation">sandbox</Link> or
        call a judge through the <Link href="#litellm">model gateway</Link>.
      </p>
      <GuideFigure
        kind="diagram"
        src="/guides/grade-system-overview.svg"
        still="/guides/grade-system-overview.png"
        fullSize="/guides/grade-system.webp"
        width={1440}
        height={800}
        caption="Django and Celery share PostgreSQL and object storage. Redis queues each run for one worker. Open the detailed map to see worker queues, integrations, exports and monitoring."
      />
      <p>
        The four grading queues handle different workloads. The other three
        handle background tasks, integrations and exports. Helm can scale each
        pool separately. The Kustomize base uses a shared pool and starts with
        sandbox execution disabled.
      </p>
      <ol>
        <li>
          Provision PostgreSQL, durable media storage and the Redis endpoints
          first. Apply deployment secrets before installing the chart. The
          migration Job runs before install and upgrade. Use schema changes
          compatible with workers still processing earlier runs.
        </li>
        <li>
          Route traffic only to ready API pods. Check{" "}
          <code>/api/v1/health/live/</code> for process health and{" "}
          <code>/api/v1/health/ready/</code> for readiness. Keep one Beat
          scheduler and check each worker pool consumes its assigned queue.
        </li>
        <li>
          Scale web replicas separately from workers. For CPU-based worker
          scaling enable <code>worker.autoscaling.enabled</code>. For backlog
          scaling, install KEDA, enable{" "}
          <code>worker.autoscaling.keda.enabled</code> and point it at the
          broker database. Verify queue depth falls after a practice burst,
          including the slower sandbox tasks.
        </li>
      </ol>
      <h2 id="scale">Plan for a submission deadline</h2>
      <p>
        Estimate how many attempts will arrive in the busiest minute. Multiply
        that rate by the measured average run time in minutes to estimate the
        busy worker slots. For example, 120 arrivals per minute at 15 seconds
        each keep about 30 slots busy before allowing for bursts, retries and
        slow model calls.
      </p>
      <p>
        With Helm, scale the busy queue separately. Check database connection
        limits, Redis memory, storage throughput and provider quotas before
        adding replicas. Run migrations once per release and verify a submission
        through to release on the new version. The{" "}
        <Link href="/docs/deployment">deployment guide</Link> covers health
        checks and operations.
      </p>
    </>
  );
}

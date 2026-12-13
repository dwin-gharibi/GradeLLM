import CodeSample from "./code-sample";
import Link from "./guide-link";

const compose = "docker compose -f docker-compose.yml";

export default function OperationsRunbook() {
  return (
    <>
      <aside>
        <strong>Before retrying</strong>, save the run URL and the time of the
        last change. Check whether another attempt already exists in{" "}
        <Link href="/runs">Runs</Link>. A second grading request can create a
        second billable run.
      </aside>

      <h2 id="sign-in">I can’t sign in</h2>
      <p>
        Open <Link href="/signin">Sign in</Link> in a private window. If the
        page won’t load, start with the{" "}
        <Link href="#health">service checks</Link>. If a form is missing, open{" "}
        <Link href="/api/auth/options/">the public sign-in options</Link> on the
        same site.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">What you see</th>
            <th scope="col">What to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              A method returns <code>false</code>
            </th>
            <td>
              Ask the platform administrator to check{" "}
              <Link href="/docs/deployment#access">sign-in settings</Link>.
              Disabling password sign-in also closes registration, password
              recovery and token refresh. Hiding API key sign-in leaves
              integrations connected.
            </td>
          </tr>
          <tr>
            <th scope="row">Too many requests (429)</th>
            <td>
              Stop repeated attempts. Wait for the retry interval in the
              response before trying again. Check whether a saved password or
              background client is also retrying.
            </td>
          </tr>
          <tr>
            <th scope="row">No reset email</th>
            <td>
              The confirmation is the same for unknown addresses. Verify the
              account email with an administrator. The default development mail
              backend writes to the API console. For delivered mail, check the
              mail backend and the link host in{" "}
              <code>GRADELLM_CONSOLE_URL</code>. Keep reset links private.
            </td>
          </tr>
          <tr>
            <th scope="row">Signed in, workspace missing</th>
            <td>
              Select the intended workspace. Ask a manager to verify your
              membership and role in{" "}
              <Link href="/settings/access">Members &amp; API keys</Link>. For
              API requests, check the workspace slug in <code>X-Tenant</code>.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="queue">A run stays pending</h2>
      <ol>
        <li>
          In <Link href="/queue">Queue and operations</Link>, select the run ID
          under <strong>In flight</strong>. Read the last entry in{" "}
          <strong>Step trace</strong>. Choose <strong>Refresh</strong> and
          compare the step count with another active run.
        </li>
        <li>
          Open the run in <Link href="/runs">Runs</Link>.{" "}
          <strong>Waiting for the grading queue</strong> means the request was
          saved and still needs dispatch. Check the broker. After connectivity
          returns, Celery Beat schedules a retry every minute. This needs a
          worker on the <code>default</code> queue.
        </li>
        <li>
          In Docker Compose, check the Beat scheduler and{" "}
          <code>worker-general</code> for dispatch retries. Once the task
          reaches the broker, check the{" "}
          <Link href="#health">worker for that queue</Link>. Leave pending work
          in place while investigating.
        </li>
      </ol>

      <h2 id="scores">A score is missing or looks wrong</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Finding</th>
            <th scope="col">Recovery</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Submission saved, no run</th>
            <td>
              Verify the assignment’s default rubric and available budget. In{" "}
              <Link href="/grade">Grade work</Link>, choose{" "}
              <strong>Existing submission</strong> and confirm the attempt.
            </td>
          </tr>
          <tr>
            <th scope="row">No test results</th>
            <td>
              Check <strong>Tests</strong> for a setup error and verify the{" "}
              <Link href="/settings/tests">suite</Link> is linked to this
              assignment or rubric version. After fixing a failed run, choose{" "}
              <strong>Run actions</strong> → <strong>Requeue</strong>. If the
              rubric version changed, start a run with that version instead.
            </td>
          </tr>
          <tr>
            <th scope="row">Unexpected zero</th>
            <td>
              In <strong>Breakdown</strong>, compare the criterion weights with
              the evidence. Check <strong>Judge scores and reasoning</strong>{" "}
              and <strong>Adjustments</strong>. For missing media, confirm{" "}
              <Link href="/docs/inputs">what the judge could read</Link> before
              deciding whether to grade again.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="release">Staff see the grade but the learner can’t</h2>
      <p>
        Check the learner and attempt under <strong>View submission</strong>.
        Then read the release status under <strong>Outcome</strong>. Completed
        grades can still be private and absent from the{" "}
        <Link href="/review">Review queue</Link>.
      </p>
      <p>
        Check the assignment’s{" "}
        <Link href="/settings/configuration?section=policy">
          release policy
        </Link>{" "}
        for a delay or manual release. Resolve any review concerns. When ready,
        a reviewer with <code>run.override</code> can select{" "}
        <strong>Run actions</strong> → <strong>Release the grade</strong> and{" "}
        <Link href="/docs/results">record a reason</Link>. Connected services
        may receive the result immediately.
      </p>

      <h2 id="imports">Imports are missing or duplicated</h2>
      <ol>
        <li>
          Open <Link href="/integrations">Integrations</Link> and select{" "}
          <strong>Activity</strong> on the expected connection. Compare the last
          import with the source timestamp. Where available, check{" "}
          <strong>Inbound deliveries</strong> for a rejected webhook.
        </li>
        <li>
          Use <strong>Check source</strong> before another sync. For{" "}
          <strong>Unmapped</strong> work, match the platform reference to the
          intended assignment. <strong>Unchanged</strong> means polling
          recognized existing work. Check the saved submission before uploading
          a copy.
        </li>
        <li>
          For apparent duplicates, compare source references, learner,
          assignment and file changes. Look for two active connections importing
          the same course. Confirm which connection owns grade delivery before
          pausing either one. Pausing also stops outgoing events.
        </li>
        <li>
          After correcting the mapping, use <strong>Sync now</strong> once on
          the active source. Refresh <strong>Activity</strong> and verify one
          expected attempt in <Link href="/submissions">Submissions</Link>.
        </li>
      </ol>

      <h2 id="notifications">An alert or gradebook update never arrived</h2>
      <p>
        For personal alerts, check the event’s <strong>Bell</strong> setting in{" "}
        <Link href="/settings#notifications">Notifications</Link>. Repeated
        events can increase the count on an unread item. A service account shows
        read-only defaults.
      </p>
      <p>
        For external delivery, check the active connection, subscribed event and{" "}
        <strong>Send results for</strong> filter. In <strong>Activity</strong>,
        check <strong>Imports and sent events</strong> for the outbound result.
        A Canvas grade needs the original imported attempt and a{" "}
        <code>grade.released</code> event. Verify the destination before
        retrying. Avoid releasing a grade again to test a connection. Use a{" "}
        <Link href="/docs/integrations">practice assignment</Link>.
      </p>
      <p>
        For duplicate alerts, compare event names and timestamps. A completed
        run and a released grade are separate events. If only published results
        belong in the channel, select <strong>Published grade and score</strong>{" "}
        and remove the extra subscription. Check for a second connection to the
        same destination.
      </p>

      <h2 id="health">Check the Docker Compose services</h2>
      <p>
        From the repository root, compare the API directly with the same request
        through the frontend. If you use overrides, include the same Compose
        files and substitute the published ports shown by{" "}
        <code>docker compose ps</code>. These checks leave stopped services off.
      </p>
      <CodeSample label="Shell · Compose health">{`${compose} ps --all
curl -sS -i http://localhost:8000/api/v1/health/
curl -sS -i http://localhost:3000/api/v1/health/`}</CodeSample>
      <table>
        <thead>
          <tr>
            <th scope="col">Result</th>
            <th scope="col">Interpretation</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Only the console fails</th>
            <td>
              Check the frontend container, its published port and the API
              upstream. The{" "}
              <Link href="/docs/deployment#docker">base Compose setup</Link>{" "}
              uses <code>http://api:8000</code> inside Docker.
            </td>
          </tr>
          <tr>
            <th scope="row">503 · unavailable</th>
            <td>
              The database check failed. Restore database connectivity before
              retrying writes.
            </td>
          </tr>
          <tr>
            <th scope="row">200 · degraded</th>
            <td>
              Read <code>checks</code>. Inspect Redis for a cache or broker
              error. For storage, verify the API can write and read a file and
              workers can access the same storage.
            </td>
          </tr>
          <tr>
            <th scope="row">200 · ok</th>
            <td>
              The API reached its dependencies. Check worker responses
              separately if the queue still isn’t moving.
            </td>
          </tr>
        </tbody>
      </table>
      <CodeSample label="Shell · Worker checks">{`for pool in worker-evaluation worker-grader worker-runner worker-general
do
  echo "$pool"
  ${compose} exec -T "$pool" python -m gradellm.core.healthcheck worker
done
${compose} exec -T beat python -m gradellm.core.healthcheck beat`}</CodeSample>
      <p>
        The evaluation pool handles analysis, the grader handles panels and the
        runner handles tests and agents. The general pool handles integrations,
        exports and default tasks. Compare{" "}
        <Link href="/docs/system-design#queues">queue progress</Link> with
        recent worker logs before restarting anything.
      </p>

      <h2 id="handoff">Hand off an unresolved issue</h2>
      <p>
        Share a short report through your team’s private support channel.
        Include one example and any recovery steps already tried. The response
        headers in your browser’s Network panel include{" "}
        <code>X-Request-ID</code>.
      </p>
      <CodeSample label="Example support note">{`14:05 UTC · Practice workspace · Docker Compose
Expected the saved attempt to start grading.
Run ID [ID] still shows “Waiting for the grading queue”.
Request ID [X-Request-ID] · API 200 degraded · broker check failed
No second grading request sent. Please check dispatch for this run.`}</CodeSample>
      <aside>
        Omit learner names, submission contents, cookies, tokens, reset links
        and credentials. Share only the relevant redacted error lines. Keep full
        logs and browser network captures private.
      </aside>
    </>
  );
}

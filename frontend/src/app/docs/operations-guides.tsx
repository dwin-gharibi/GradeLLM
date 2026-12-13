import { Screenshot } from "./screenshot";
import Link from "./guide-link";

import CodeSample from "./code-sample";

export function Integrations() {
  return (
    <>
      <p>
        Start with{" "}
        <Link href="/docs/connectors">the connector setup guide</Link> for the
        fields and verification steps for your platform. This walkthrough
        follows one assignment through Canvas.
      </p>
      <h2 id="canvas">Connect a Canvas assignment</h2>
      <p>
        Try one submission in a test course before connecting a live class. You
        need <code>analytics.read</code> to open the catalog and{" "}
        <code>integration.manage</code> to configure the connection. Use a
        Canvas token that can read submissions and post grades for that course.
      </p>
      <ol>
        <li>
          In <Link href="/settings/assignments">Assignments</Link>, choose a
          practice assignment such as <strong>Sum two integers</strong> from{" "}
          <Link href="/docs/first-grade">your first grade</Link>. Match the
          default rubric’s total points to the Canvas assignment. Turn off
          automatic release for this assignment in{" "}
          <Link href="/settings/configuration?section=policy">
            Grade policies
          </Link>
          .
        </li>
        <li>
          Open <Link href="/integrations">Integrations</Link>, choose{" "}
          <strong>Add connection</strong> and search for Canvas. Give the
          connection a recognizable label and turn off <strong>Active</strong>{" "}
          while you set it up.
        </li>
        <li>
          Read the two IDs from the Canvas assignment URL. For{" "}
          <code>https://school.example/courses/18/assignments/42</code>, enter{" "}
          <code>https://school.example</code> as the base URL, <code>18</code>{" "}
          as the course ID and <code>42</code> as the external assignment ID.
          Put the access token in <strong>Credentials</strong>.
        </li>
        <li>
          Under <strong>Incoming submissions</strong>, map platform reference{" "}
          <code>42</code> to <strong>Sum two integers</strong>. Leave the
          default assignment blank to skip other references. Turn on{" "}
          <strong>Grade on import</strong>.
        </li>
        <li>
          Select <strong>Published grade and score</strong>. Under{" "}
          <strong>Send results for</strong>, choose{" "}
          <strong>Selected assignments only</strong> and select{" "}
          <strong>Sum two integers</strong>. Save the connection.
        </li>
      </ol>

      <h2 id="import">Preview the import</h2>
      <p>
        Select <strong>Check source</strong>. This preview leaves submissions
        and the sync position unchanged. Some connectors can only check
        credentials or configuration.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Preview</th>
            <th scope="col">What to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Ready</th>
            <td>
              New or changed work matches an assignment. Confirm the expected
              count.
            </td>
          </tr>
          <tr>
            <th scope="row">Unchanged</th>
            <td>
              The source returned the same work again. Polling skips another
              grading run.
            </td>
          </tr>
          <tr>
            <th scope="row">Unmapped</th>
            <td>
              Use <strong>Edit mapping</strong> to match any reference you
              expected to import.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="gradebook">Verify the score in Canvas</h2>
      <ol>
        <li>
          From the connection menu, choose <strong>Resume</strong>, then{" "}
          <strong>Sync now</strong>. Open <strong>Activity</strong> to confirm
          how many submissions arrived. A queued sync can take a moment.
        </li>
        <li>
          Open the imported submission and{" "}
          <Link href="/docs/results">review its result</Link>. If grading failed
          to start, fix the rubric and choose{" "}
          <strong>Existing submission</strong> in{" "}
          <Link href="/grade">Grade work</Link>.
        </li>
        <li>
          Release the test grade. Check the outbound entry in{" "}
          <strong>Activity</strong>, then confirm the points against the same
          learner in the Canvas gradebook.
        </li>
      </ol>
      <aside>
        <strong>Missing a gradebook update?</strong> GradeLLM verifies that the
        submission came through the same connection. Uploading a copy or setting
        a source label in the <Link href="/docs/api">API</Link> cannot authorize
        a gradebook update. Also check the assignment filter and the{" "}
        <code>grade.released</code> subscription.
      </aside>
      <h2 id="notifications">Notify a reviewer privately</h2>
      <Screenshot name="push-destinations" />
      <p>
        Add a separate ntfy connection for staff. Enter the server root, a
        private topic and a token with publish access. Select only{" "}
        <strong>Review requested</strong> (<code>run.needs_review</code>) and
        limit delivery to the practice assignment.{" "}
        <strong>Test connection</strong> checks the settings locally. Confirm
        delivery with a flagged test run and check the topic for the alert.
      </p>
    </>
  );
}

export function Workspace() {
  return (
    <>
      <h2 id="scope">Choose who the change affects</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Your goal</th>
            <th scope="col">Where to start</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Make this browser easier to read</th>
            <td>
              Open <strong>Customize appearance</strong> in the toolbar. Adjust
              spacing, icons, illustrations or motion. These choices follow you
              across workspaces in this browser.
            </td>
          </tr>
          <tr>
            <th scope="row">Set defaults for the team</th>
            <td>
              Open <Link href="/settings/configuration">Configuration</Link> and
              keep <strong>Workspace defaults</strong> selected. Search for a
              setting such as <strong>Daily budget</strong>.
            </td>
          </tr>
          <tr>
            <th scope="row">Make an exception for one task</th>
            <td>
              Choose the assignment under <strong>Apply settings to</strong>. It
              inherits the workspace values until you override them.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        If a teammate sees a different layout, check their browser preferences.
        Choosing <strong>Workspace</strong> for spacing and accent color follows
        the shared defaults again.
      </p>

      <h2 id="grace-period">Give one assignment a grace period</h2>
      <ol>
        <li>
          Check the due date in{" "}
          <Link href="/settings/assignments">Assignments</Link>. In
          Configuration, select that assignment and search for{" "}
          <strong>Grace period</strong>.
        </li>
        <li>
          Enter <code>2</code> hours. For a 4 pm deadline, any configured late
          penalty starts after 6 pm. Use <strong>Check</strong> to validate the
          draft.
        </li>
        <li>
          Open the change count to compare saved and proposed values. Enter a
          reason such as “Lab closed early on Friday” and choose{" "}
          <strong>Save</strong>.
        </li>
        <li>
          To remove the exception later, select{" "}
          <strong>Use the inherited value instead</strong> and save again.
          Future changes to the workspace grace period will apply.
        </li>
      </ol>
      <aside>
        <strong>Recover a workspace setting.</strong> For an unsaved change, use{" "}
        <strong>Undo edit</strong>. For saved workspace defaults, open{" "}
        <strong>History</strong> and compare versions before restoring.
        Restoring applies the selected version immediately and records a new
        one.
      </aside>

      <h2 id="access">Give people and services access</h2>
      <Screenshot name="roles-comparison" />
      <h3>Invite a teammate</h3>
      <p>
        Open <Link href="/settings/access">Members &amp; API keys</Link> and
        compare roles by permission. Choose <strong>Add member</strong>, enter
        their email and review the selected role before adding them. Membership
        starts immediately. GradeLLM does not send an invitation email. Share
        the console address privately. Existing users can sign in as usual.
      </p>
      <p>
        For a new local account, ask the member to select{" "}
        <strong>Forgotten your password?</strong> on the sign-in page and enter
        the address you added. The first password requires{" "}
        <Link href="/docs/deployment#access">password sign-in and reset</Link>{" "}
        plus working email delivery. If either option is disabled, arrange
        account setup with the platform administrator first.
      </p>
      <h3>Connect a service</h3>
      <p>
        Choose <strong>Issue key</strong>, name the service, set an expiry and
        review every selected permission. For an upload-only portal, select only{" "}
        <code>submission.write</code> and set <code>auto_evaluate</code> to{" "}
        <code>false</code> in its <Link href="/docs/api">API requests</Link>.
        Omit <code>grading_request_id</code> for this key. For retries and
        grading, follow the <Link href="/docs/multipart">upload guide</Link>.
      </p>
      <p>
        Copy the secret once into the service’s secret store. Keep it out of
        browser code. When replacing a key, verify a request with the new key
        before revoking the old one.
      </p>
    </>
  );
}

const compose = "docker compose -f docker-compose.yml";

export function Deployment() {
  return (
    <>
      <h2 id="choose">Choose where GradeLLM will run</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Goal</th>
            <th scope="col">Start here</th>
            <th scope="col">What you need</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Try grading on a laptop</td>
            <td>
              <Link href="#docker">Docker Compose</Link>
            </td>
            <td>Docker and a private local volume</td>
          </tr>
          <tr>
            <td>Run one installation for a team</td>
            <td>
              <Link href="/docs/ansible">Ansible and Caddy</Link>
            </td>
            <td>A dedicated Linux host, DNS and backups</td>
          </tr>
          <tr>
            <td>Scale workers independently</td>
            <td>
              <Link href="/docs/kubernetes">Helm or Kustomize</Link>
            </td>
            <td>
              A cluster with ingress, PostgreSQL, Redis and shared storage
            </td>
          </tr>
          <tr>
            <td>Provision AWS dependencies</td>
            <td>
              <Link href="/docs/infrastructure">Terraform or OpenTofu</Link>
            </td>
            <td>
              A state backend, AWS account and access to a Kubernetes namespace
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        For a public release, leave automatic grade release off while you work
        through the <Link href="/docs/release">release checklist</Link>.
      </p>
      <h2 id="docker">Start GradeLLM with Docker Compose</h2>
      <p>
        Run these commands from the repository root on a private development
        host. Compose starts PostgreSQL, Redis, Django, Next.js, four Celery
        worker pools and one Beat scheduler. The runner needs Docker socket
        access and a shared sandbox directory. The published ports include the
        database and broker. Restrict access to trusted machines.
      </p>
      <p>
        Choose a judge before starting the services. The default{" "}
        <code>claude</code> judge needs <code>ANTHROPIC_API_KEY</code>. To use
        OpenRouter, set <code>GRADELLM_DEFAULT_JUDGES=openrouter</code> and
        supply <code>OPENROUTER_API_KEY</code>. Keep keys in your shell
        environment or a private <code>.env</code> file. Model calls can incur
        charges.
      </p>
      <p>
        The base stack uses a shared media volume. For{" "}
        <Link href="/docs/minio#setup">MinIO</Link>, use the storage guide’s
        Compose command for every start. Keep any existing project name and
        local overrides so the services use the right data.
      </p>
      <CodeSample label="Shell · Build and start">{`${compose} build api frontend sandbox-image
${compose} up -d --no-build
${compose} ps --all`}</CodeSample>
      <p>
        Sign in at <code>http://localhost:3000/signin</code> or create a
        workspace at <code>http://localhost:3000/signin/new</code>. Django
        listens on port <code>8000</code>. If a local override publishes the
        console on <code>3100</code> and the API on <code>8100</code>, use those
        ports throughout the examples. Check the published ports with{" "}
        <code>docker compose ps</code>.
      </p>
      <aside>
        Beat schedules maintenance and retries. Check that it and the four{" "}
        <Link href="/docs/system-design#queues">worker pools</Link> are running.
        Use <strong>Sync now</strong> to import connected work on demand.
      </aside>

      <h3>Check a fresh installation</h3>
      <CodeSample label="Shell · Local health checks">{`curl -fsS http://localhost:3000/api/v1/health/
curl -fsS http://localhost:8000/api/v1/health/
${compose} ps --all`}</CodeSample>
      <p>
        Look for <code>status</code> equal to <code>ok</code> on both routes. If
        only the API answers, inspect the frontend startup log. If both fail,
        check the API, PostgreSQL and Redis first. Keep private logs on the
        host.
      </p>
      <p>
        Try the <Link href="/docs/first-grade">two-solution exercise</Link>.
        Compare the passed and failed test evidence, then download one report.
        To pause the stack without losing the database, run{" "}
        <code>{compose} stop</code>. Resume with the same start command.
      </p>
      <h3>Create a workspace with registration closed</h3>
      <p>
        With operator access to the API container, you can create a new local
        owner while public registration stays disabled. Use a private terminal,
        a new email and an unused workspace slug. Password sign-in must be
        enabled to use this account. The owner has no platform administration
        privileges.
      </p>
      <CodeSample label="Shell · Docker workspace owner">{`${compose} exec api python manage.py create_workspace --name "Practice lab" --slug practice-lab --email owner@example.edu`}</CodeSample>
      <h2 id="access">Control registration and sign-in</h2>
      <p>
        Before changing access, check the effective options through the console
        origin. This public endpoint needs no credentials. Replace the local
        address with your deployment URL when checking production.
      </p>
      <CodeSample label="Shell · Check sign-in options">
        {
          "curl --fail --silent --show-error http://localhost:3000/api/auth/options/"
        }
      </CodeSample>
      <p>
        Expect four booleans named <code>registration</code>,{" "}
        <code>password_login</code>, <code>password_reset</code> and{" "}
        <code>key_login</code>. Before inviting new members, check that both
        password options are true and test recovery with a practice account. Set{" "}
        <code>GRADELLM_CONSOLE_URL</code> to the browser-facing origin. Verify
        that a reset link arrives and opens there. The development email backend
        prints messages to the API console by default. Treat reset links as
        credentials.
      </p>
      <h3>Keep a private route for recovery</h3>
      <p>
        Open <strong>Platform sign-in settings</strong> in Django admin on the
        API server. With base Compose, use{" "}
        <code>
          http://localhost:8000/admin/tenancy/platformaccess/1/change/
        </code>
        . Only a platform superuser or a staff account with{" "}
        <code>tenancy.change_platformaccess</code> can save changes. This policy
        applies to every workspace.
      </p>
      <p>
        Production disables Django admin by default. To use it, enable{" "}
        <code>DJANGO_ADMIN_ENABLED</code> or set Helm’s{" "}
        <code>config.adminEnabled</code> to <code>true</code>. The chart’s
        ingress sends only <code>/api</code> to Django. A request to{" "}
        <code>/admin/</code> on the public console goes to the frontend. Route a
        private HTTPS management hostname to the Django API service, configure
        its allowed host and trusted CSRF origin, and restrict access to
        administrators. Verify sign-in there before disabling any console login
        method.
      </p>
      <h3>Change the deployment policy</h3>
      <ul>
        <li>
          To close public registration, disable{" "}
          <strong>Public registration</strong>. Existing users can still sign
          in.
        </li>
        <li>
          To stop password sign-in, disable <strong>Password sign-in</strong>.
          This also stops new registrations, password resets, password changes
          and token refresh. Existing access tokens work until expiry.
        </li>
        <li>
          To keep password sign-in and handle recovery manually, disable{" "}
          <strong>Password reset</strong>. New local members will also need help
          setting their first password.
        </li>
        <li>
          To remove the API key form, disable{" "}
          <strong>API key sign-in in the console</strong>. Service keys keep
          their API access. Revoke a key under Members &amp; API keys to stop
          its use.
        </li>
      </ul>
      <p>
        Select <strong>Save</strong>, then reload the sign-in page in a private
        window. Check the options endpoint again. If the console no longer
        accepts sign-ins, use the independent Django admin login on the private
        route to re-enable a method. Choose{" "}
        <strong>Inherit deployment default</strong> to restore an environment
        setting. A saved override takes precedence over that setting.
      </p>
      <h2 id="request-flow">Find where a request stops</h2>
      <CodeSample label="Shell · Check services">{`curl -sS http://localhost:8000/api/v1/health/
curl -sS http://localhost:3000/api/v1/health/
${compose} logs --tail=80 frontend api worker-evaluation worker-grader worker-runner worker-general beat`}</CodeSample>
      <table>
        <thead>
          <tr>
            <th scope="col">Symptom</th>
            <th scope="col">Next check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Only the console fails</th>
            <td>
              Check frontend startup logs, the published port and the proxy
              upstream <code>http://api:8000</code>.
            </td>
          </tr>
          <tr>
            <th scope="row">Health says degraded</th>
            <td>
              Read the individual cache, broker and storage checks. The API can
              still return HTTP 200 while one is failing.
            </td>
          </tr>
          <tr>
            <th scope="row">Grading stays queued</th>
            <td>
              Find the pending run in <Link href="/queue">Queue</Link>. Check
              logs for the{" "}
              <Link href="/docs/system-design#queues">
                assigned worker pool
              </Link>{" "}
              and check Beat if dispatch retries have stopped.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="rollout">Roll out a production release</h2>
      <ol>
        <li>
          Pin application images, configure TLS and use shared PostgreSQL and
          object storage. Confirm that a worker can read an asset written by the
          API.
        </li>
        <li>
          Supply separate Redis URLs for <code>CELERY_BROKER_URL</code>,{" "}
          <code>CELERY_RESULT_BACKEND</code> and <code>REDIS_URL</code>. The
          example uses databases 0, 1 and 2 respectively. Keep the broker
          address stable while work is queued.
        </li>
        <li>
          Run migrations once per release. Helm uses a pre-upgrade hook. With
          Kustomize, wait for the <code>gradellm-migrate</code> Job to finish
          before rolling out workloads. Keep one Beat scheduler.
        </li>
        <li>
          Grade a known submission and verify the score and evidence. Monitor
          request latency, database connections, queue age, retries and provider
          errors during rollout.
        </li>
      </ol>
      <p>
        For independent queue scaling, use the Helm chart with KEDA pointed at
        the task broker. Set each pool’s ceiling from measured throughput,
        available nodes and model quotas. See{" "}
        <code>infra/helm/gradellm/README.md</code> and{" "}
        <code>infra/k8s/README.md</code> in the repository for release steps.
      </p>
    </>
  );
}

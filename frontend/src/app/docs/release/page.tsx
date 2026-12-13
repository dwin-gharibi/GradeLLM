import { GuidePage, guideMetadata } from "../guide-page";
import CodeSample from "../code-sample";
import Link from "../guide-link";

export const metadata = guideMetadata("release");

export default function Page() {
  return (
    <GuidePage slug="release">
      <h2 id="before">Prepare a reversible release</h2>
      <p>
        Record the image versions, migration state, active worker pools and
        current queue age. Choose a rollout owner and agree on thresholds for
        errors, latency and unprocessed work. Verify a restore of PostgreSQL and
        submitted files. Keep real notifications, automatic release and
        gradebook writes off in the practice workspace.
      </p>
      <h2 id="check">Check the deployment from both sides</h2>
      <p>
        From a browser network, inspect the four sign-in options. From inside
        the API container, check production settings, migrations and
        dependencies. The full health report is intended for operators. Caddy
        restricts public access to it in the Ansible installation.
      </p>
      <CodeSample label="Shell · From the browser network">{`curl -fsS https://grade.example.edu/api/auth/options/`}</CodeSample>
      <CodeSample label="Shell · Inside the API container">{`python manage.py check --deploy
python manage.py migrate --check
curl -fsS -H 'Host: grade.example.edu' http://127.0.0.1:8000/api/v1/health/`}</CodeSample>
      <p>
        Use an allowed Host header when connecting over loopback. Expect{" "}
        <code>status</code> to be <code>ok</code>. A readiness probe alone
        cannot tell you whether each external judge, sandbox or gradebook
        accepts a request. Check those paths separately.
      </p>
      <h2 id="exercise">Run a practice class</h2>
      <ol>
        <li>
          <strong>Access.</strong> Sign in as an instructor and two students in
          separate browser sessions. Verify recovery with a test inbox if
          enabled. Check that an uninvited account cannot create a workspace
          when registration is off.
        </li>
        <li>
          <strong>Import.</strong> Create a question and rubric. Import two
          distinct answers with attachments, one missing an expected
          requirement. Check filenames, learner IDs and receipt counts. Repeat a{" "}
          <Link href="/docs/multipart">retry-safe upload</Link> using its
          original request ID and confirm that no extra attempt appears.
        </li>
        <li>
          <strong>Grade.</strong> Run one passing and one failing test. Inspect
          the runner, exit code and evidence. If using models, check the actual
          model name, cost and tool transcript against the{" "}
          <Link href="/docs/agents#live-example">example reviewer records</Link>
          . Investigate any fallback, refusal or turn limit.
        </li>
        <li>
          <strong>Review.</strong> Compare the scores with the expected rubric.
          Verify that a student cannot see the other submission or either
          unreleased result. Correct one score and confirm that the reason
          appears in the audit history.
        </li>
        <li>
          <strong>Release.</strong> Publish one result to a test recipient.
          Verify the destination account and grade. Leave the second result
          private and check it never arrives. Correct the released score and
          verify that both the grade and report disappear from the learner’s
          account until you release them again. External systems may still hold
          the original result. For external connectors, use a provider test
          account with a verified mapping.
        </li>
        <li>
          <strong>Export.</strong> Download a PDF and compare its total with the
          CSV, JSON and released grade. Check that the same student sees the
          intended feedback and cannot open another student’s report.
        </li>
      </ol>
      <h2 id="load">Measure your own workload</h2>
      <p>
        Use an isolated installation with synthetic files.{" "}
        <code>infra/load/cohort.py</code> exercises many learner records under
        one operator. <code>infra/load/student_sessions.py</code> creates
        separate student logins and checks authorization before and after
        release. The latter uses a disposable database and disables the accounts
        it creates. Run neither against a live class.
      </p>
      <p>
        Measure concurrent users, file sizes, submission rate, time to first
        grade, p95 queue age and model throttling. Increase traffic gradually.
        Confirm workers drain the backlog after each peak. A large row count
        alone cannot establish how many simultaneous students the installation
        supports.
      </p>
      <h2 id="recovery">Pause and recover</h2>
      <p>
        Pause new imports and deliveries if a grade reaches the wrong recipient,
        a migration fails or a queue grows beyond your agreed limit. Keep the
        failed run IDs and timestamps. Inspect{" "}
        <Link href="/docs/troubleshooting">the affected stage</Link>. Restore
        prior images only when they can read the current schema and queued task
        format. Reconcile previously accepted deliveries before retrying, then
        repeat the practice class.
      </p>
    </GuidePage>
  );
}

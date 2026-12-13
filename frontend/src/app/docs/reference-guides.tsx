import CodeSample from "./code-sample";
import Link from "./guide-link";

export function ExportGuide() {
  return (
    <>
      <h2 id="scope">Decide which attempts belong in the file</h2>
      <p>
        Open <Link href="/exports">Exports</Link> with{" "}
        <code>analytics.read</code>. To create an archive in the console you
        also need <code>run.read</code> and either <code>rubric.read</code> or{" "}
        <code>submission.write</code>. An assignment export takes the newest
        graded run for each submission. It can include multiple submissions from
        one learner and grades awaiting release.
      </p>
      <aside>
        <strong>Count rows before you share a gradebook</strong>
        <p>
          Mina hands in two solutions. You grade the first once and the revision
          twice. If each submission has a grade, you get two rows. The
          revision’s row uses its newest graded run. To publish only the
          approved attempt, check the run ID against{" "}
          <Link href="/docs/results">the released result</Link>.
        </p>
      </aside>
      <h2 id="archive">Build an assignment archive</h2>
      <ol>
        <li>
          Choose <strong>New export</strong> and select the practice assignment.
        </li>
        <li>
          Choose a format explicitly. Leaving the list empty uses the server’s
          default bundle, which also contains individual reports and evidence.
        </li>
        <li>
          For a colleague who needs to review scoring without seeing names, turn
          on <strong>Redact learner identities</strong>. This replaces
          identifying fields with consistent pseudonyms. Read free text,
          filenames and evidence for personal details before sharing.
        </li>
        <li>
          Select <strong>Start export</strong>. Expand the short job ID to see
          the assignment, selected formats, expiration and archive contents.
          Choose <strong>Download</strong> when it’s ready.
        </li>
      </ol>
      <table>
        <thead>
          <tr>
            <th scope="col">Format</th>
            <th scope="col">Use it for</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>cohort.csv</code>
            </th>
            <td>
              Import rows into a gradebook. Check the learner and attempt
              columns before matching records.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>cohort.xlsx</code>
            </th>
            <td>
              Review a spreadsheet with an instructor. Check the points scale
              against the assignment.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>cohort.jsonl</code>
            </th>
            <td>Read one structured result at a time in an analysis job.</td>
          </tr>
          <tr>
            <th scope="row">
              <code>evidence.jsonl</code>
            </th>
            <td>
              Investigate specific observations. Restrict this file to
              authorized reviewers.
            </td>
          </tr>
        </tbody>
      </table>
      <h2 id="api">Export a specific set of runs</h2>
      <p>
        Use the <Link href="/docs/api#authentication">workspace headers</Link>{" "}
        and list supported format names at{" "}
        <code>GET /api/v1/exports/formats/</code>. For a curated export, replace
        the example run ID with a run UUID from the same workspace. Send this
        JSON to <code>POST /api/v1/export-jobs/</code>.
      </p>
      <CodeSample label="JSON · selected runs">{`{
  "run_ids": ["2e43874a-588f-4708-99bc-09f50d86ebaa"],
  "formats": ["cohort.csv"],
  "redact": true
}`}</CodeSample>
      <p>
        To request the entire assignment, replace <code>run_ids</code> with{" "}
        <code>assignment</code> set to its UUID. The{" "}
        <Link href="/docs/multipart">submission upload API</Link> uses an
        assignment slug instead.
      </p>
      <ol>
        <li>
          Keep the job <code>id</code> from HTTP 202. Check{" "}
          <code>GET /api/v1/export-jobs/{"{id}"}/</code> until the status is{" "}
          <code>ready</code>, <code>failed</code> or <code>expired</code>. Stop
          polling on a terminal status.
        </li>
        <li>
          Compare the returned run IDs and contents to your selection. IDs
          outside this workspace may be omitted. Check the file after download.
        </li>
        <li>
          While the archive is ready, request{" "}
          <code>GET /api/v1/export-jobs/{"{id}"}/link/</code>. Download from the
          signed URL before <code>expires_at</code>. Anyone with the URL can
          retrieve the archive while it’s valid. Keep it out of logs and chat.
        </li>
      </ol>
      <h2 id="recovery">Find a missing row or download</h2>
      <p>
        Search by the job ID or format on the current page. For a missing row,
        check that the submission has a grade. Compare attempts in{" "}
        <Link href="/docs/compare">Compare runs</Link>. A new grade created
        after the archive was built requires a fresh export.
      </p>
      <p>
        For a pending job, check the worker consuming the <code>exports</code>{" "}
        queue and the{" "}
        <Link href="/docs/troubleshooting#health">storage health check</Link>.
        For a failed job, record the displayed error before retrying. Create a
        new export if the archive has expired.
      </p>
    </>
  );
}

export function Glossary() {
  return (
    <>
      <h2 id="records">Assignment, submission and run</h2>
      <p>
        An <strong>assignment</strong> contains the question and its default
        grading rules. A <strong>submission</strong> records one hand-in,
        including its files, learner and attempt number. A <strong>run</strong>{" "}
        is one evaluation of that work.
      </p>
      <p>
        If you fix a test and grade the same submission again, the learner still
        has one attempt. Compare the two runs to see what changed. If the
        learner revises the solution and hands it in again, look for the new
        attempt in <Link href="/submissions">Submissions</Link>.
      </p>
      <h2 id="status">What each run status means</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Status</th>
            <th scope="col">What to do</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>pending</code>
            </th>
            <td>
              GradeLLM has recorded the request. If it stays here,{" "}
              <Link href="/docs/troubleshooting#queue">
                check dispatch and workers
              </Link>
              .
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>detecting</code>
            </th>
            <td>
              GradeLLM is identifying files and formats. Verify that the saved
              files match the hand-in.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>running</code>
            </th>
            <td>Open the run to follow tests, agents and judge activity.</td>
          </tr>
          <tr>
            <th scope="row">
              <code>aggregating</code>
            </th>
            <td>
              Evidence is being combined into criterion scores. Wait for the
              final result.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>needs_review</code>
            </th>
            <td>
              Automatic processing has stopped for a person to{" "}
              <Link href="/docs/results">review the finding</Link>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>completed</code>
            </th>
            <td>
              Check the grade’s release time before telling a learner the result
              is visible.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>failed</code> or <code>cancelled</code>
            </th>
            <td>
              Processing stopped. Record the run ID and check the last step and
              error before trying again.
            </td>
          </tr>
        </tbody>
      </table>
      <h2 id="points">Score, evidence and confidence</h2>
      <p>
        A <strong>criterion</strong> is one part of a rubric, such as
        correctness. Its <strong>weight</strong> sets how much it contributes. A
        criterion worth 40 points with a score ratio of 0.75 contributes 30
        points before adjustments.
      </p>
      <p>
        <strong>Evidence</strong> is an observation behind a score, such as a
        failed input case or a judge’s citation. A <strong>judge</strong>{" "}
        assesses a criterion. A panel’s{" "}
        <Link href="/docs/judges#read-consensus">consensus</Link> combines its
        responses. <strong>Disagreement</strong> describes the spread of their
        scores.
      </p>
      <p>
        <strong>Confidence</strong> describes support for a result. A score of
        80% at 60% confidence still earns 80% before adjustments. Inspect weak
        or conflicting evidence before release. An <strong>override</strong>{" "}
        records a reviewer’s correction and reason.
      </p>
      <h2 id="visibility">Pass, review and release</h2>
      <p>
        <strong>Pass</strong> means the grade meets the applicable threshold.{" "}
        <strong>Review</strong> routes a result to staff for a decision.{" "}
        <strong>Release</strong> makes an approved grade available to the linked
        learner. A passing result can be complete and still private.
      </p>
      <p>
        An <Link href="/docs/integrity">integrity flag</Link> records a finding
        for investigation. A reviewer should check the underlying work and the
        grade’s release state separately.
      </p>
      <h2 id="identifiers">Workspace, keys and identifiers</h2>
      <p>
        A <strong>workspace</strong> is the organization that owns a course’s
        records. The API calls it a <strong>tenant</strong>. A{" "}
        <strong>slug</strong> is a readable identifier such as{" "}
        <code>integer-sums</code>. A <strong>UUID</strong> identifies a record
        such as a saved submission or a grading run. A request UUID helps the
        service recognize a <Link href="/docs/multipart#fields">retry</Link>.
      </p>
      <p>
        A <Link href="/docs/access">role</Link> groups permissions for a member.
        A service key’s <strong>scopes</strong> authorize specific API
        operations. A <strong>webhook</strong> delivers an event to a configured
        destination. Use <Link href="/docs/webhooks">grade.released</Link> to
        follow publication.
      </p>
    </>
  );
}

import CodeSample from "./code-sample";
import Link from "./guide-link";

export default function TransferGuide() {
  return (
    <>
      <h2 id="first-batch">Import a practice roster</h2>
      <p>
        Start with two fictional learners in a practice workspace. Check the
        active workspace before choosing a file. Learner records identify
        submissions and results. To give someone a login, follow the separate{" "}
        <Link href="/docs/access">workspace access guide</Link>.
      </p>
      <ol>
        <li>
          Open <Link href="/exports?dataset=learners">Imports and exports</Link>
          , choose <strong>Learners</strong> under <strong>Dataset</strong> and
          select <strong>Import</strong>.
        </li>
        <li>
          Download the <strong>CSV template</strong>, replace its sample row
          with the records below and save as UTF-8. The first line is the
          header. For structured data, use the <strong>JSON template</strong>.
        </li>
      </ol>
      <CodeSample label="learners.csv">{`display_name,email
Ava Reed,ava@example.org
Sam Rivera,sam@example.org`}</CodeSample>
      <ol start={3}>
        <li>
          Choose the file under <strong>Import file</strong>. Select{" "}
          <strong>Preview import</strong> and verify both names and the count.
          Row 1 means the first learner. A duplicate email, including a
          difference in capitalization, blocks the batch.
        </li>
        <li>
          Choose <strong>Review and import</strong>, verify the dataset and
          filename, then select <strong>Confirm import</strong>. Check the two
          records in <Link href="/learners">Learners</Link>.
        </li>
      </ol>
      <aside>
        Each batch accepts up to 200 rows and 1 MiB. The server checks the
        records again before saving them together. Correct any errors in the
        original file and select it again. If the connection drops after
        confirmation, look for the new records before retrying.
      </aside>

      <h2 id="submission-files">Attach work to the right learner</h2>
      <p>
        Import an <Link href="/exports?dataset=assignments">assignment</Link>{" "}
        with the following slug and title. Skip this step if the assignment
        already exists. Imports create new records, so use the assignment editor
        to revise an existing deadline or rubric.
      </p>
      <CodeSample label="assignments.csv">{`slug,title
statistics,Calculate the mean`}</CodeSample>
      <p>
        Switch the dataset to{" "}
        <Link href="/exports?dataset=submissions">Submissions</Link> and choose{" "}
        <strong>Import</strong> again. Each attempt needs its own{" "}
        <code>external_ref</code>. Match the assignment slug and a unique
        learner email. For a short answer, use a single <code>text</code> field.
        To preserve filenames, use <code>files</code> as shown here.
      </p>
      <CodeSample label="submissions.json">{`[
  {
    "assignment": "statistics",
    "learner_email": "ava@example.org",
    "external_ref": "statistics-001",
    "files": [
      {"path": "answer.md", "text": "The mean is 5."},
      {"path": "data/values.csv", "text": "value\\n3\\n7\\n"}
    ]
  }
]`}</CodeSample>
      <p>
        Supply up to 16 UTF-8 text files of 120 KiB each within the batch and
        deployment limits. Use unique relative paths. For binary files and
        archives, use the <Link href="/docs/inputs">submission workflow</Link>.
        The import records an attempt without executing the files, grading or
        sending notifications. Verify the files in{" "}
        <Link href="/submissions">Submissions</Link>, then select{" "}
        <strong>Existing submission</strong> in{" "}
        <Link href="/grade">Grade work</Link> when ready to grade.
      </p>

      <h2 id="grade-corrections">Correct a criterion without publishing</h2>
      <ol>
        <li>
          In <Link href="/exports?dataset=grades">Grades</Link>, select{" "}
          <strong>Export</strong>, choose an assignment and download CSV or
          JSON. Each row represents one scored criterion. For total scores by
          run, download <strong>Reports</strong> instead.
        </li>
        <li>
          Keep just the rows that need corrections. Preserve the run UUID,
          criterion key and <code>original_points</code>. For example, if the
          original score was 6 out of 10, change <code>points</code> to 8 and
          set <code>reason</code> to “The empty input case is handled on line
          14.”
        </li>
        <li>
          Choose <strong>Import</strong> and preview the new values. Each reason
          needs at least eight characters. An unchanged score, repeated
          criterion on the same run, out-of-range value or stale original blocks
          the batch.
        </li>
        <li>
          Confirm the import and inspect the adjustments in{" "}
          <Link href="/runs">Runs</Link>. Only completed or review-pending runs
          with an unreleased grade qualify. The correction leaves an audit trail
          and recalculates totals. Judge calibration and release remain separate
          decisions.
        </li>
      </ol>

      <h2 id="download">Choose the right file for the audience</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Format</th>
            <th scope="col">Use it for</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">CSV</th>
            <td>
              Spreadsheet review. Text that could start a formula receives a
              leading apostrophe. Check it before reimporting.
            </td>
          </tr>
          <tr>
            <th scope="row">JSON</th>
            <td>
              Literal values and structured files. Submission exports list up to
              16 files with available inline text. Check <code>file_count</code>{" "}
              and retrieve missing or binary work from the submission.
            </td>
          </tr>
          <tr>
            <th scope="row">PDF</th>
            <td>
              A printable summary. Review names, addresses and release status
              before sending it to anyone.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        CSV and JSON downloads support up to 2,000 records. PDF supports 200.
        The size ceiling is 8 MiB. Filter submissions, grades and reports by
        assignment to reduce the selection. For a larger class or a detailed
        report package, see <Link href="/docs/exports">export archives</Link>.
        Dataset files can contain unreleased scores and identifying details.
        Keep them in approved storage and restrict recipients.
      </p>

      <h2 id="board-sharing">Share standings without sharing a gradebook</h2>
      <p>
        An imported scoreboard starts private. Supply <code>slug</code>,{" "}
        <code>title</code> and a list of assignment slugs. Separate multiple
        slugs with semicolons in CSV. Start with anonymous rankings and check
        the entries in <Link href="/scoreboards">Scoreboards</Link>.
      </p>
      <CodeSample label="scoreboards.csv">{`slug,title,assignments,ranking,naming
practice,Practice standings,statistics,percentage,anonymous`}</CodeSample>
      <ul>
        <li>
          <strong>Workspace only</strong> keeps rankings inside the workspace.
          Personal dashboards can still show each learner’s own released work.
        </li>
        <li>
          <strong>Entrants only</strong> uses personal links. Issue a link
          through <code>POST /api/v1/participant-links/</code> with the{" "}
          <code>learner</code> and <code>scoreboard</code> UUIDs. Set{" "}
          <code>expires_at</code> and deliver the returned URL privately. Revoke
          it with <code>POST /api/v1/participant-links/{"{id}"}/revoke/</code>.
        </li>
        <li>
          <strong>Anyone with the link</strong> opens rankings without sign-in.
          Review the naming option before selecting <strong>Copy link</strong>.
          Use <strong>New link</strong> to replace a public URL. Personal links
          have their own revocation controls.
        </li>
      </ul>
      <p>
        Issuing, listing and revoking personal links requires{" "}
        <code>submission.read</code> and <code>submission.write</code>. Public
        and entrant standings include released grades only. Removing access
        cannot recall a file or screenshot already shared.
      </p>

      <h2 id="transfer-api">Automate a checked transfer</h2>
      <p>
        Follow the <Link href="/docs/api">API authentication guide</Link>. Send
        the file content as a string in a JSON request. Check <code>valid</code>{" "}
        and <code>errors</code> even on HTTP 200. After reviewing the preview,
        send the same content with <code>apply</code> set to <code>true</code>{" "}
        and verify <code>applied</code>.
      </p>
      <CodeSample label="POST /api/v1/exports/transfer/learners/">{`{
  "format": "csv",
  "content": "display_name,email\\nAva Reed,ava@example.org\\n",
  "apply": false
}`}</CodeSample>
      <p>
        For a download, use an authenticated GET such as{" "}
        <code>
          /api/v1/exports/transfer/reports/json/?assignment=statistics
        </code>
        . Reports support export only. Both preview and confirmation require the
        listed read and write permissions.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Dataset</th>
            <th scope="col">Read</th>
            <th scope="col">Additional import permission</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Learners and submissions</th>
            <td>
              <code>submission.read</code>
            </td>
            <td>
              <code>submission.write</code>
            </td>
          </tr>
          <tr>
            <th scope="row">Assignments</th>
            <td>
              <code>rubric.read</code>
            </td>
            <td>
              <code>rubric.write</code>
            </td>
          </tr>
          <tr>
            <th scope="row">Grades and reports</th>
            <td>
              <code>run.read</code> and <code>submission.read</code>
            </td>
            <td>
              <code>run.override</code> for grades
            </td>
          </tr>
          <tr>
            <th scope="row">Scoreboards</th>
            <td>
              <code>run.read</code>
            </td>
            <td>
              <code>rubric.write</code>
            </td>
          </tr>
        </tbody>
      </table>
    </>
  );
}

import { GuidePage, guideMetadata } from "../guide-page";
import Link from "../guide-link";

export const metadata = guideMetadata("evidence");

export default function Page() {
  return (
    <GuidePage slug="evidence">
      <h2 id="run">Start with the exact attempt</h2>
      <p>
        A learner asks why a solution passed two of three tests but earned only
        four points out of ten. Before changing the grade, identify which test
        ran, what it checked and how many points it carried. Reviewing the
        timeline requires <code>run.read</code>. Students can use the{" "}
        <Link href="/docs/learners#read-feedback">feedback guide</Link> to
        review their own released results.
      </p>
      <ol>
        <li>
          Open the <Link href="/evidence">Evidence explorer</Link> and choose
          the evaluation under <strong>Run</strong>. Use{" "}
          <strong>Load older runs</strong> if necessary. A single submission can
          have several evaluations.
        </li>
        <li>
          Choose <strong>Open the run</strong> to confirm the rubric and
          criterion score. With submission access, use{" "}
          <strong>View submission</strong> to check the file and attempt the
          learner is asking about.
        </li>
        <li>
          Return to the explorer and choose <strong>Clear filters</strong> if it
          appears. The search and source filters can stay in place when you
          change runs.
        </li>
      </ol>

      <h2 id="find">Find the check behind a score</h2>
      <p>
        Select <strong>Test execution</strong> under{" "}
        <strong>All sources</strong>. Search for{" "}
        <code>tests.defined.pass_ratio</code> to find summaries from instructor
        test suites. For the example above, the summary might report four of ten
        points, two cases passed and one failed.
      </p>
      <ol>
        <li>
          Expand the summary. Read the <strong>Evidence key</strong>, the
          producer and version under <strong>Source</strong>, and the{" "}
          <strong>Criterion key</strong> when present.
        </li>
        <li>
          Choose <strong>Same source</strong> to see the other records from that
          producer and version. This replaces the previous filters. Search for{" "}
          <code>tests.defined.case</code> and the suite slug to narrow the list
          again.
        </li>
        <li>
          Select <strong>Violations &amp; errors</strong>. Expand the failed
          case and look for the suite and case identifiers. Check for a setup
          error or skipped cases before deciding that the program returned the
          wrong answer.
        </li>
        <li>
          Check the case weights in the{" "}
          <Link href="/docs/tests">test suite</Link>. If two passing cases earn
          two points each and the failed case carries six, the suite awarded
          4/10. Its points ratio is 40%. The final criterion can also use other
          evidence.
        </li>
      </ol>
      <aside>
        <strong>Same criterion</strong> brings together findings linked to that
        rubric key. <strong>Same file</strong> groups observations by path.
        These actions appear only when the observation has the corresponding
        link. A suite-wide summary may have no file path.
      </aside>

      <h2 id="sources">Check what the source can establish</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Source</th>
            <th scope="col">What to verify</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Test execution</th>
            <td>
              Read the case outcome and setup messages. The same category
              includes records explaining why a check could not run. A passing
              case establishes behavior only for the conditions tested.
            </td>
          </tr>
          <tr>
            <th scope="row">Static analysis or rule check</th>
            <td>
              Inspect the matching file, location and rule. Finding a function
              definition establishes its presence. Calling it with an empty
              input requires a separate check.
            </td>
          </tr>
          <tr>
            <th scope="row">AI judge or visual analysis</th>
            <td>
              Compare the interpretation with the actual text, image or page and
              the rubric language. A predicted runtime failure needs
              confirmation from an executed case.
            </td>
          </tr>
          <tr>
            <th scope="row">
              Derived result, external service or human review
            </th>
            <td>
              Identify the calculation, service or reviewer behind the finding.
              Check the inputs and recorded time before treating a summary as
              independent confirmation.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        <strong>Deterministic only</strong> includes static analysis, rule
        checks and test execution. It can include an error.{" "}
        <strong>Below 50% confidence</strong> helps prioritize uncertain
        observations. Confidence describes a finding, so a high-confidence
        failure can earn zero points.
      </p>

      <h2 id="missing">Work out why a result is missing</h2>
      <ul>
        <li>
          <strong>No observations match.</strong> Clear the linked observation
          and other filters. Every search term must match somewhere in the
          indexed text of the same row. Try a filename, criterion key or
          producer separately. Use <strong>Show more observations</strong> to
          move past the first 25 results.
        </li>
        <li>
          <strong>No observations yet.</strong> Check the run status. Active
          timelines refresh automatically. For a finished run, choose{" "}
          <strong>Refresh</strong> and inspect the planned steps and errors on
          the run. A missing result leaves the question open.
        </li>
        <li>
          <strong>Cases did not run.</strong> Search for{" "}
          <code>tests.defined.setup</code> or <code>tests.defined.changed</code>
          . The latter means a selected suite changed after the grading request.
          Verify the intended version and{" "}
          <Link href="/docs/sandboxes">sandbox availability</Link> before
          requesting another evaluation.
        </li>
      </ul>

      <h2 id="share">Hand off a finding for review</h2>
      <p>
        Use <strong>Copy link</strong> on the expanded row to open that
        observation in its original run. The recipient needs workspace access to
        the run timeline. <strong>Copy key</strong> copies a searchable
        identifier that may recur across runs. Include the run ID when citing
        it. Keep private test details in the reviewer workspace.
      </p>
      <p>
        After a repair, use <Link href="/docs/compare">Compare</Link> to check
        the same criterion in both evaluations. Verify the intended run again
        before <Link href="/docs/results">correcting or releasing a grade</Link>
        .
      </p>
    </GuidePage>
  );
}

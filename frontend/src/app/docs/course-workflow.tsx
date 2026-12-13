import CodeSample from "./code-sample";
import Link from "./guide-link";

export default function CourseWorkflow() {
  return (
    <>
      <h2 id="reuse-question">Reuse the question and its grading rules</h2>
      <p>
        Use the practice workspace from{" "}
        <Link href="/docs/first-grade">your first grade</Link>. You’ll grade
        three fictional learners, check one revision and catch a solution that
        passes the test but fails the assignment.
      </p>
      <p>
        Use an <strong>Instructor</strong> account to submit work and start
        grading. A <strong>Grader</strong> can review, correct and release
        results. Ask a workspace administrator to check the{" "}
        <Link href="/settings/configuration?section=policy">
          grade policies
        </Link>{" "}
        before you start. Under <strong>Apply settings to</strong>, select{" "}
        <strong>Sum two integers</strong> if assignment overrides are available.
        Keep <strong>Release grades automatically</strong> off for this
        exercise.
      </p>
      <ol>
        <li>
          In <Link href="/assignments">Assignments</Link>, open{" "}
          <strong>Sum two integers</strong>. Check the instructions in{" "}
          <strong>Assignment brief</strong> and choose{" "}
          <strong>Grade a new solution</strong>.
        </li>
        <li>
          Under <strong>Scoring rubric</strong>, keep the assignment default.
          Check that <strong>Correctness</strong> is worth 10 points. Choosing a
          different rubric here changes only this run.
        </li>
        <li>
          Select <strong>Continue to solution</strong>, then{" "}
          <strong>Paste or upload</strong>.
        </li>
      </ol>

      <h2 id="class-sample">Grade three answers to the same question</h2>
      <p>
        Enter each row separately. Start with Mina and paste this function into{" "}
        <strong>Solution text</strong>. Set <strong>Solution file name</strong>{" "}
        to <code>solution.py</code> each time. For the next two learners,
        replace only the return line.
      </p>
      <CodeSample label="Mina’s first attempt">
        {"def add(a, b):\n    return abs(a + b)"}
      </CodeSample>
      <table>
        <thead>
          <tr>
            <th scope="col">Learner name and email</th>
            <th scope="col">Return line</th>
            <th scope="col">
              Result for <code>add(-1, -2)</code>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              Mina
              <br />
              mina@example.org
            </th>
            <td>
              <code>return abs(a + b)</code>
            </td>
            <td>3, fails</td>
          </tr>
          <tr>
            <th scope="row">
              Ari
              <br />
              ari@example.org
            </th>
            <td>
              <code>return a + b</code>
            </td>
            <td>−3, passes</td>
          </tr>
          <tr>
            <th scope="row">
              Noor
              <br />
              noor@example.org
            </th>
            <td>
              <code>return -abs(a + b)</code>
            </td>
            <td>−3, passes</td>
          </tr>
        </tbody>
      </table>
      <p>
        Select <strong>Choose judges and tests</strong>. Choose only{" "}
        <code>heuristic</code> and the <strong>Integer sums</strong> suite. Look
        for <strong>Correctness · Counts toward execution</strong> and confirm
        the summary shows one judge, one test case and 10 points. Select{" "}
        <strong>Start grading</strong>. Check <strong>Tests</strong> against the
        table, then return to the assignment for the next learner.
      </p>
      <aside>
        <strong>Why did Noor pass?</strong> The only case checks a negative sum.
        Noor’s function always returns zero or a negative number. For{" "}
        <code>add(2, 3)</code> it returns −5. The offline judge cannot verify
        the arithmetic. Read the solution before accepting the score.
      </aside>

      <h2 id="attempts">Record Mina’s revision</h2>
      <p>
        Choose <strong>Grade a new solution</strong> again. Use Mina’s original
        name and the exact same email, <code>mina@example.org</code>. A name
        alone doesn’t match a previous upload. Grade the corrected file with the
        same rubric, judge and test.
      </p>
      <CodeSample label="Mina’s second attempt">
        {"def add(a, b):\n    return a + b"}
      </CodeSample>
      <p>
        In <Link href="/submissions">Submissions</Link>, filter by assignment
        and search for Mina’s email. Expect two attempts. Open each one and
        check <strong>Grading history</strong> for the run time.
      </p>
      <h3>When the files haven’t changed</h3>
      <ul>
        <li>
          For work already saved or imported, select <strong>Grade</strong> on
          the submission. A new run keeps the original files and attempt number.
        </li>
        <li>
          If the solution was saved but the run couldn’t be confirmed, use{" "}
          <strong>Retry grading</strong> on the same screen. If you’ve left the
          page, check <strong>Grading history</strong> first.
        </li>
        <li>
          On the assignment, <strong>Find ungraded work</strong> lists
          submissions with no runs. Check failed runs separately. The{" "}
          <strong>Graded runs</strong> count includes repeat grades, so use the
          class roster to check who is missing.
        </li>
      </ul>

      <h2 id="compare-attempts">Compare the two attempts</h2>
      <p>
        In <Link href="/compare">Compare</Link>, choose Mina’s earlier run as{" "}
        <strong>Baseline</strong> and the later run as{" "}
        <strong>Comparison</strong>. Match the times to the grading history. Use{" "}
        <strong>Open run</strong> and <strong>View submission</strong> on either
        side to verify the attempt if the times are close.
      </p>
      <p>
        Expand <strong>Correctness</strong> and check{" "}
        <strong>Evidence by source</strong>. The negative case should change
        from failed to passed. Execution accounts for 40% of this criterion when
        both sources contribute. That’s four of the ten points. Check the
        judge’s contribution and any adjustments if the total changed by a
        different amount.
      </p>

      <h2 id="feedback">Check the feedback against the code</h2>
      <p>
        Open Noor’s run from <Link href="/runs">Runs</Link>. Read{" "}
        <strong>Feedback</strong>, especially <strong>What cost marks</strong>{" "}
        and <strong>Suggestions</strong> when present. Look for a specific
        input, the observed result and a next step.
      </p>
      <aside>
        <strong>Example feedback for Noor</strong>
        <p>
          Your function handles two negative inputs. Try <code>add(2, 3)</code>.
          It returns −5 because <code>-abs</code> forces every positive sum
          below zero. Return the sum directly, then check both positive and
          negative pairs.
        </p>
      </aside>
      <p>
        The original rubric awards zero when positive pairs fail. If the score
        conflicts with that rule, follow the{" "}
        <Link href="/docs/results">correction steps</Link> and check the report
        again.
      </p>
      <h3>Try a second test case</h3>
      <p>
        In <Link href="/settings/tests">Tests</Link>, open the action menu for{" "}
        <strong>Integer sums</strong> and choose <strong>Edit</strong>. Select{" "}
        <strong>Add a case</strong>. Use the key <code>positive</code>, the
        description <code>Adds two positive integers</code>, one point and an
        expected exit code of zero.
      </p>
      <CodeSample label="Positive-pair test command">
        {"python -c 'from solution import add; assert add(2, 3) == 5'"}
      </CodeSample>
      <p>
        Select <strong>Save changes</strong>. Grade all four saved submissions
        with the revised suite. Expect two passes for Ari and Mina’s second
        attempt. Mina’s first attempt and Noor’s answer each pass one case.
        Applying the written rule by hand gives Mina 5 points for adding
        positive pairs and Noor 0 because that requirement is missing. Check
        both automated scores against those marks.
      </p>

      <h2 id="release-checklist">Check each result before release</h2>
      <aside>
        <strong>Who can see the result?</strong> Instructors can inspect tests,
        judge reasoning and held grades. A signed-in student sees only released
        results linked to their learner account in <strong>Runs</strong>,
        including the score and available feedback. Typing an email on a staff
        upload doesn’t create that account link.
      </aside>
      <ol>
        <li>
          Match the learner, assignment and intended attempt. If your course
          uses the latest attempt, choose Mina’s second submission.
        </li>
        <li>
          Resolve any <Link href="/review">review flags</Link>. Confirm the
          final points, adjustments and feedback agree. Leave uncertain results
          on hold.
        </li>
        <li>
          Check <Link href="/docs/integrations">connected destinations</Link>.
          Keep these practice results unpublished. For a real class, confirm the
          course and recipient before releasing a grade.
        </li>
        <li>
          With permission to override grades, open <strong>Run actions</strong>,
          choose <strong>Release the grade</strong>, enter a reason of at least
          eight characters and confirm <strong>Release</strong>. Verify that{" "}
          <strong>Outcome</strong> shows <strong>released</strong>.
        </li>
      </ol>
      <p>
        If you released the wrong result, choose{" "}
        <strong>Send back for review</strong>, explain why and confirm{" "}
        <strong>Send back</strong>. This hides the grade from the learner in
        GradeLLM. Check any connected gradebook separately because it may
        already have received the score.
      </p>
    </>
  );
}

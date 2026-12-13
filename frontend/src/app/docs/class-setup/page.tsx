import CodeSample from "../code-sample";
import { GuidePage, guideMetadata } from "../guide-page";
import Link from "../guide-link";

export const metadata = guideMetadata("class-setup");

export default function Page() {
  return (
    <GuidePage slug="class-setup">
      <h2 id="workspace">Start with one instructor and one student</h2>
      <p>
        Set up a short writing assignment and try it with one student before
        adding the class. You’ll check that the student can find the question,
        submit a file and read the grade only after you release it. This
        exercise needs a grading worker and a judge. It requires no code
        execution.
      </p>
      <p>
        Start as a workspace owner or administrator. If you already have an
        empty workspace, use it. If public registration is available, choose{" "}
        <Link href="/signin/new">Create a workspace</Link>. Enter{" "}
        <strong>Writing seminar</strong> under <strong>Organisation</strong> and{" "}
        <code>writing-seminar</code> under <strong>Address</strong>. Use your
        own email and password. If registration is closed, ask the platform
        administrator to{" "}
        <Link href="/docs/ansible#owner">create the first owner</Link>.
      </p>

      <h2 id="rubric">Prepare a 100-point writing rubric</h2>
      <p>
        Open <Link href="/rubrics">Rubrics</Link>, choose{" "}
        <strong>New rubric</strong> and select <strong>Research essay</strong>.
        Set <strong>Rubric name</strong> to <em>Library recommendation</em> and{" "}
        <strong>Slug</strong> to <code>library-recommendation</code>. Keep the
        template’s points. Expand each criterion and adapt{" "}
        <strong>What earns these points?</strong> to the task.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Criterion</th>
            <th scope="col">Full credit</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Argument · 40</th>
            <td>Recommend a shift and explain one drawback of that choice.</td>
          </tr>
          <tr>
            <th scope="row">Evidence · 35</th>
            <td>Compare both visitor counts accurately and cite the log.</td>
          </tr>
          <tr>
            <th scope="row">Structure · 25</th>
            <td>
              State the recommendation first, then support it with reasons.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Update the full-credit example in each criterion’s{" "}
        <strong>Scoring levels</strong> to match. Open <strong>Preview</strong>,
        verify that the three criteria add up to 100 and choose{" "}
        <strong>Create rubric</strong>.
      </p>

      <h2 id="assignment">Give the class a complete brief</h2>
      <p>
        Open <Link href="/settings/assignments">Settings · Assignments</Link>{" "}
        and select <strong>New assignment</strong>. Enter{" "}
        <em>Choose a library shift</em> under <strong>Title</strong> and{" "}
        <code>library-shift</code> under <strong>Slug</strong>. Paste the
        following into <strong>Instructions</strong>.
      </p>
      <CodeSample label="Assignment instructions">{`The library can fund one extra staff shift. Which shift should it choose?

Library visitor log, week 1
Morning shift    120 visits
Evening shift    150 visits

Submit one file named recommendation.md. Write 80 to 120 words.
State your recommendation first. Compare both counts, cite the log
and explain one drawback of your choice.

Argument 40 points · Evidence 35 points · Structure 25 points`}</CodeSample>
      <p>
        Select <strong>Library recommendation</strong> under{" "}
        <strong>Default rubric</strong>. Pick a future <strong>Due</strong> date
        in the displayed time zone. Leave <strong>Late penalty per day</strong>{" "}
        at zero for this exercise. Choose <strong>Create assignment</strong>.
        Open the title in <Link href="/assignments">Assignments</Link> and check
        the deadline and <strong>Assignment brief</strong> as a student would
        read them.
      </p>

      <h2 id="policy">Allow one revision and review every grade</h2>
      <ol>
        <li>
          Open <Link href="/settings/configuration">Configuration</Link>. Under{" "}
          <strong>Apply settings to</strong>, choose{" "}
          <strong>Choose a library shift</strong>. Check that the selected scope
          shows the assignment before changing any values.
        </li>
        <li>
          Use <strong>Find a setting</strong> to set{" "}
          <strong>Maximum attempts</strong> to <code>2</code>. Turn off{" "}
          <strong>Accept new attempts after release</strong> and{" "}
          <strong>Release grades automatically</strong>.
        </li>
        <li>
          Choose <strong>Check</strong>, review the changes, enter{" "}
          <em>Allow one revision before instructor review</em> under{" "}
          <strong>Reason for change</strong> and select <strong>Save</strong>.
          Tell students which attempt counts and when revisions close.
        </li>
      </ol>

      <h2 id="student">Verify the student account and hand-in</h2>
      <ol>
        <li>
          In <Link href="/settings/access">Members &amp; API keys</Link>, select{" "}
          <strong>Add member</strong> and enter the student’s email. Choose{" "}
          <strong>Student</strong> under <strong>Role</strong> and select{" "}
          <strong>Add</strong>. Verify the role beside their email. Viewer gives
          access to work across the class.
        </li>
        <li>
          Share the workspace name, <Link href="/signin">sign-in page</Link> and{" "}
          <Link href="/docs/learners">student guide</Link> privately. Membership
          does not send an email. A new local user needs{" "}
          <Link href="/docs/deployment#access">working password recovery</Link>.
          Ask them to select <strong>Forgotten your password?</strong> and set
          their first password.
        </li>
        <li>
          Ask the student to open <strong>Assignments</strong>, find{" "}
          <code>library-shift</code> and read the brief. In{" "}
          <Link href="/submissions">Submissions</Link>, choose{" "}
          <strong>Add a submission</strong>, select the assignment, attach{" "}
          <code>recommendation.md</code> and choose <strong>Submit</strong>. The
          first receipt should show attempt 1 and one file.
        </li>
      </ol>
      <aside>
        <strong>Check who owns the attempt.</strong> A Student account ties the
        hand-in to its signed-in user. Entering someone’s email on a staff
        upload or importing a roster alone does not give that account access to
        a grade.
      </aside>

      <h2 id="release">
        Grade one attempt and confirm the student can read it
      </h2>
      <ol>
        <li>
          As the instructor, open the assignment and select{" "}
          <strong>Find ungraded work</strong>. Open the student’s attempt, check{" "}
          <strong>Files</strong> and choose <strong>Set up grading</strong>.
        </li>
        <li>
          Confirm the default rubric and select{" "}
          <strong>Continue to solution</strong>. Check the filename and attempt
          number. Select <strong>Choose judges and tests</strong>, select an
          approved text judge and choose <strong>Start grading</strong>. If only{" "}
          <code>heuristic</code> is available, assess the argument and use of
          evidence yourself.
        </li>
        <li>
          Check <strong>Breakdown</strong> and <strong>Feedback</strong>. Either
          shift can earn full credit. A student who chooses mornings should
          still acknowledge that evenings drew 30 more visits. Follow the{" "}
          <Link href="/docs/results">review and release steps</Link>.
        </li>
        <li>
          Ask the student to reopen their attempt and select{" "}
          <strong>View grade</strong>. Confirm that they can read the score and
          feedback. Repeat the{" "}
          <Link href="/docs/access#add-members">membership check</Link> for the
          rest of the class.
        </li>
      </ol>
    </GuidePage>
  );
}

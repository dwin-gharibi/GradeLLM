import { Screenshot } from "./screenshot";
import Link from "./guide-link";
import CodeSample from "./code-sample";

export function FirstGrade() {
  return (
    <>
      <h2 id="question">Set a question worth 10 points</h2>
      <p>
        Use an instructor account in a practice workspace. This exercise saves
        real records and needs a grading worker with sandbox tests enabled.
        Check the <Link href="/docs/deployment#docker">Docker setup</Link> if
        tests are unavailable. Ask a workspace manager to keep{" "}
        <strong>Release grades automatically</strong> off for the practice
        workspace. Open <Link href="/grade">Grade work</Link> and select{" "}
        <strong>Create a question</strong> under{" "}
        <strong>Question source</strong>.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">What to enter</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Question title</th>
            <td>Sum two integers</td>
          </tr>
          <tr>
            <th scope="row">Question and instructions</th>
            <td>
              In <code>solution.py</code>, write <code>add(a, b)</code> to
              return the sum of two integers. Handle positive numbers, negative
              numbers and zero. Return the answer without printing it.
            </td>
          </tr>
          <tr>
            <th scope="row">Scoring rubric</th>
            <td>Create a single-criterion rubric</td>
          </tr>
          <tr>
            <th scope="row">What earns full credit?</th>
            <td>
              Award 10 points for correct sums across all signs and zero without
              printing, 5 for a function that adds positive pairs but misses
              another requirement, and 0 if it cannot add positive pairs.
            </td>
          </tr>
          <tr>
            <th scope="row">Include test results in the score</th>
            <td>Enable this option. Leave the test weight at 40%.</td>
          </tr>
          <tr>
            <th scope="row">Maximum points</th>
            <td>10</td>
          </tr>
        </tbody>
      </table>
      <p>
        Select <strong>Save and continue</strong>. You can reuse this assignment
        and its single criterion, <strong>Correctness</strong>, for another
        learner.
      </p>

      <h2 id="solution">Enter a working solution</h2>
      <p>
        Choose <strong>Paste or upload</strong>. Enter{" "}
        <code>Example learner</code> for <strong>Learner name</strong> and paste
        this into <strong>Solution text</strong>.
      </p>
      <CodeSample label="Python">
        {"def add(a, b):\n    return a + b"}
      </CodeSample>
      <p>
        The <strong>Solution file name</strong> field appears after you paste.
        Change <code>solution.txt</code> to <code>solution.py</code> so the test
        can import the function. Select <strong>Choose judges and tests</strong>
        .
      </p>

      <h2 id="test">Test a negative sum</h2>
      <ol>
        <li>
          In <strong>Judge panel</strong>, select a configured model that can
          review the code. The next step checks the arithmetic independently.
        </li>
        <li>
          Select <strong>Add test suite</strong>. Name it{" "}
          <code>Integer sums</code> and use <code>integer-sums-demo</code> as
          the identifier. Keep the shell runtime. Set{" "}
          <strong>Scores which criterion</strong> to{" "}
          <strong>Correctness</strong>.
        </li>
        <li>
          Select <strong>Add a case</strong>. Enter <code>negative</code> for
          the key and <code>Adds two negative integers</code> for{" "}
          <strong>What it checks</strong>. Keep the expected exit code at 0 and
          points at 1.
        </li>
      </ol>
      <p>
        Paste this into the case’s <strong>Command</strong> field. The sandbox
        runs it against the learner’s file.
      </p>
      <CodeSample label="Test command">
        {"python -c 'from solution import add; assert add(-1, -2) == -3'"}
      </CodeSample>
      <p>
        Select <strong>Define</strong>. Check that the suite is selected and
        shows <strong>Correctness · Counts toward execution</strong>. The
        summary should read <strong>1 judge · 1 test case · 10 points</strong>.
        The case’s one point determines the execution result. It adds no extra
        point to the rubric. Select <strong>Start grading</strong>.
      </p>
      <aside>
        <strong>Did the solution save?</strong> If the run could not be
        confirmed, use <strong>View submission</strong> to check{" "}
        <strong>Grading history</strong>. Open the matching run if it exists.
        Otherwise, return to the same screen and use{" "}
        <strong>Retry grading</strong> after fixing the reported issue. This
        reuses the saved files and attempt number.
      </aside>

      <h2 id="failing-case">Make the same test fail</h2>
      <p>
        When the run finishes, open <strong>Tests</strong>. Expect{" "}
        <strong>1 passed · 0 failed</strong> under{" "}
        <strong>Instructor tests</strong>. In <strong>Breakdown</strong>, check
        how the judge and test contributed. This rubric gives the judge 60% and
        execution 40% when both are available.
      </p>
      <p>
        Return to <Link href="/grade">Grade work</Link>. Choose{" "}
        <strong>Sum two integers</strong> and{" "}
        <strong>Continue to solution</strong>. Use a second sample learner, the
        same filename, judge and suite, and this version.
      </p>
      <CodeSample label="Python with a sign error">
        {"def add(a, b):\n    return abs(a + b)"}
      </CodeSample>
      <p>
        The function now returns 3 instead of −3. Expect{" "}
        <strong>0 passed · 1 failed</strong>. Under <strong>Test cases</strong>,
        select <strong>Failed</strong> and search for <code>negative</code>.
        Check the case details. An import error means Python couldn’t load{" "}
        <code>solution.py</code>. An assertion failure means the function ran
        and returned an unexpected value.
      </p>
      <p>
        Open both runs in <Link href="/compare">Compare</Link> and expand{" "}
        <strong>Correctness</strong> to see the change. You can leave practice
        grades on hold while you{" "}
        <Link href="/docs/results">review the evidence</Link>. Then{" "}
        <Link href="/docs/tests#write-cases">add a positive pair and zero</Link>{" "}
        to catch errors that a single negative case would miss.
      </p>
    </>
  );
}

export function Grading() {
  return (
    <>
      <h2 id="points">Divide 100 points across three criteria</h2>
      <p>
        Open <Link href="/rubrics">Rubrics</Link>, select{" "}
        <strong>New rubric</strong> and choose <strong>Software project</strong>
        . For a larger version of the{" "}
        <Link href="/docs/first-grade">integer exercise</Link>, keep the
        template’s 100 points and give each criterion a distinct job.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Criterion</th>
            <th scope="col">Points</th>
            <th scope="col">Evidence to look for</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Correctness</th>
            <td>50</td>
            <td>The function returns the right value for each input pair.</td>
          </tr>
          <tr>
            <th scope="row">Code quality</th>
            <td>30</td>
            <td>
              Names convey intent. The function has no unnecessary branches or
              side effects.
            </td>
          </tr>
          <tr>
            <th scope="row">Documentation</th>
            <td>20</td>
            <td>
              A usage example includes the input and expected return value.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Expand each criterion and edit <strong>What earns these points?</strong>{" "}
        In <strong>Documentation</strong>, open <strong>Scoring levels</strong>.
        Edit the 20-point level to require a call and its expected result. Keep
        the zero-point level for a missing example. Choose{" "}
        <strong>Add level</strong>, enter <code>10</code> under{" "}
        <strong>Score</strong> and describe the partial answer as{" "}
        <em>Shows add(2, 3) but omits the return value</em>. These examples
        guide judgments. They do not run code.
      </p>

      <Screenshot name="rubric-weights" />
      <h2 id="evidence">Choose how evidence contributes</h2>
      <p>
        For <strong>Correctness</strong>, open <strong>Evidence weights</strong>
        . Set <strong>Execution</strong> to 80 and <strong>Judges</strong> to
        20. Leave the other weights at zero. If tests earn 75% and judges award
        100%, the combined result is 80%, or 40 of the 50 points before
        adjustments.
      </p>
      <p>
        In the run’s <strong>Breakdown</strong>, look for 30 points from
        execution and 10 from judges in this example. If execution is missing,
        GradeLLM can calculate a score from the remaining evidence. Check{" "}
        <strong>Tests</strong> before accepting that score. A missing test and a
        failed test have different consequences.
      </p>
      <aside>
        <strong>Keep the evidence key stable.</strong> Tests use it to find a
        criterion. A metric check alone cannot measure a result. A worker must
        report matching evidence for its penalty, bonus or blocking rule to
        apply.
      </aside>
      <p>
        In <strong>Judging &amp; review</strong>, try <strong>Mean</strong>{" "}
        under <strong>Combine judge scores</strong>. Set{" "}
        <strong>Review below confidence (%)</strong> to <code>60</code> and{" "}
        <strong>Review above disagreement (%)</strong> to <code>25</code>. A
        criterion with 55% confidence now calls for review even if it earned
        full points. Set the separate <strong>Pass mark (%)</strong> in{" "}
        <strong>Rubric details</strong>. Use <strong>Preview</strong> to check
        the scale, then select <strong>Create rubric</strong>.
      </p>

      <h2 id="trial">Run a small trial</h2>
      <ol>
        <li>
          Open <Link href="/grade">Grade work</Link>. Choose the assignment and
          your rubric version. Select <strong>Existing submission</strong> to
          reuse work already in the workspace.
        </li>
        <li>
          Choose an available judge for the written explanation. Review metered
          models in <Link href="/judges">Judges</Link> before using them across
          a class.
        </li>
        <li>
          Add separate cases for positive pairs, negative pairs, mixed signs and
          zero. Link the suite to <strong>Correctness</strong> and confirm it
          counts toward execution before starting.
        </li>
      </ol>
      <h3>When you revise a rubric</h3>
      <p>
        Saving a protected rubric creates a new version and preserves earlier
        grades. Tests linked to the old version stay there. Assignment tests
        still apply. Check <Link href="/settings/tests">Test suites</Link> and
        select the new version explicitly before grading again. To make it the
        default for future submissions, edit the assignment in{" "}
        <Link href="/settings/assignments">Settings · Assignments</Link>, select
        the intended version under <strong>Default rubric</strong> and choose{" "}
        <strong>Save changes</strong>.
      </p>
    </>
  );
}

export function Inputs() {
  return (
    <>
      <h2 id="criterion">Try a single criterion</h2>
      <p>
        Use <Link href="/judge">Judge anything</Link> to try a question against
        one answer without creating an assignment. For a recorded learner
        attempt and reusable rubric, use <Link href="/grade">Grade work</Link>.
      </p>
      <p>
        To reuse a saved scale, choose <strong>Use rubric criterion</strong>.
        Search by rubric title or slug, select the version and criterion, and
        check the points, guidance and score anchors. Choose{" "}
        <strong>Apply criterion</strong> to copy them into this request. Editing
        the criterion or point limit drops its reference, anchors and unedited
        guidance. <strong>Clear criterion</strong> keeps the answer and files.
        The saved rubric stays unchanged. For its tests and evidence weights,
        use <Link href="/grade">Grade work</Link>.
      </p>
      <p>
        Suppose a learner presents a chart comparing two months. Enter this in{" "}
        <strong>Criterion</strong>.
      </p>
      <CodeSample label="Criterion">
        {
          "Award 2 points for identifying the trend, 2 for citing both values with units, and 1 for explaining the change. Quote the evidence for each award."
        }
      </CodeSample>
      <p>
        Set <strong>Out of</strong> to 5. Paste the following into{" "}
        <strong>Content</strong>, or attach the learner’s original chart and use{" "}
        <strong>Add text or code</strong> to include their explanation.
      </p>
      <CodeSample label="Sample answer">
        {
          "Library visits rose from 120 in April to 150 in May. The increase was 30 visits, or 25% of April’s total."
        }
      </CodeSample>
      <p>
        Under <strong>Guidance and seed</strong>, use <strong>Guidance</strong>{" "}
        to clarify that the last point rewards an accurate calculation of the
        change. The figures alone cannot explain why visits rose. If a judge
        invents a cause, check its reasoning against the learner’s words.
      </p>

      <Screenshot name="judging-editor" />
      <h2 id="readable">Check what the judge can read</h2>
      <p>
        Select <strong>Attach files</strong> or drop up to eight nonempty files,
        totaling at most 8 MiB. <strong>Inspect files</strong> uploads them to
        your workspace and previews extracted text and metadata without asking a
        judge. Check <strong>Extracted text</strong> for the figures and units.
        If the preview misses a scanned page, follow the{" "}
        <Link href="/docs/file-checks#documents">document and OCR checks</Link>.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Input</th>
            <th scope="col">What to verify</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">PDF, DOCX or code</th>
            <td>
              Look for missing tables, lost indentation or an empty extraction.
              Paste the relevant passage if needed.
            </td>
          </tr>
          <tr>
            <th scope="row">Chart or image</th>
            <td>
              For layout, plotted values and visual design, keep{" "}
              <strong>Image pixels</strong> under{" "}
              <strong>Image evidence</strong> and select a judge marked{" "}
              <strong>multimedia</strong>.
            </td>
          </tr>
          <tr>
            <th scope="row">Audio</th>
            <td>
              Under <strong>Recording evidence</strong>,{" "}
              <strong>Local sample</strong> transcribes up to 30 seconds of
              speech when FFmpeg and a Vosk model are installed.
            </td>
          </tr>
          <tr>
            <th scope="row">Video</th>
            <td>
              A local sample uses up to eight frames. These still need a
              multimedia judge.
            </td>
          </tr>
        </tbody>
      </table>
      <h3>Grade the wording in a still image</h3>
      <p>
        Choose <strong>Text only (OCR)</strong> under{" "}
        <strong>Image evidence</strong>. Select the{" "}
        <strong>OCR language</strong> for the uploaded images, then choose{" "}
        <strong>Inspect files</strong>. Check the recognized words, numbers and
        units against the original. If the image says “150 visits” and the
        preview reads “15 visits”, upload a clearer image or remove it and paste
        a verified transcript.
      </p>
      <p>
        Local OCR requires Tesseract and the selected language packs on the
        server. It gives text judges, including the offline heuristic, access to
        the writing without the image pixels. It cannot show where a point falls
        on a chart. Full recordings and sampled video frames still require a
        multimedia judge. After grading, check the reading method and language
        under <strong>File evidence</strong>.
      </p>
      <aside>
        <strong>Match the question to the sample.</strong> If the conclusion
        comes at the end, use <strong>Full recording</strong> with a compatible
        multimedia judge or supply a transcript. A transcript can support a
        claim about wording, but it cannot show whether the chart was legible.
      </aside>

      <h2 id="feedback">Read the panel’s feedback</h2>
      <p>
        Under <strong>Judge profile</strong>, keep{" "}
        <strong>Choose judges individually</strong> to compare multiple models.
        A <Link href="/docs/judges#profiles">saved profile</Link> uses one base
        judge and its saved mode. Read <strong>Profile instructions</strong>{" "}
        before adding guidance.
      </p>
      <p>
        Check the available <Link href="/judges">judges</Link> and any metered
        labels. For multiple judges, choose how their scores combine under{" "}
        <strong>Consensus</strong>. Select <strong>Judge it</strong>. If you
        attached files, review <strong>File evidence</strong>. Under{" "}
        <strong>Individual scores</strong>, select a bar to read that judge’s
        reasoning. The combined score stays the same. Choose{" "}
        <strong>Show all judges</strong> to compare the responses.
      </p>
      <p>
        Try a second answer that says the increase was 20%. That calculation
        divides 30 by May’s 150 visits. To measure growth from April, the
        denominator must be 120. Check whether the judge identifies the error
        while preserving credit for the trend and the two reported counts.
      </p>
      <p>
        To collect work from a course platform, see{" "}
        <Link href="/docs/integrations">Importing submissions</Link>.
      </p>
    </>
  );
}

export function Results() {
  return (
    <>
      <h2 id="review">Start with the reason for review</h2>
      <p>
        Open the <Link href="/review">Review queue</Link>, find the learner and
        select <strong>Review run</strong>. Read{" "}
        <strong>Held for human review</strong>. A low-confidence grade calls for
        a closer look at the evidence. The learner may still have answered
        correctly.
      </p>
      <ol>
        <li>
          Use <strong>View submission</strong> to verify the learner, attempt
          and original file. Check the assignment instructions.
        </li>
        <li>
          In <strong>Breakdown</strong>, find the disputed criterion. Read its
          source weights and <strong>Judge scores and reasoning</strong>.
        </li>
        <li>
          In <strong>Tests</strong>, check what actually ran. A missing Python
          module and a wrong return value call for different responses.
        </li>
        <li>
          Use <strong>Evidence timeline</strong> to trace a finding to the
          worker that produced it. Check <strong>Adjustments</strong> for
          changes applied after scoring.
        </li>
      </ol>

      <Screenshot name="graded-submission" />
      <p>
        For a disputed test, choose <strong>Failed</strong> in{" "}
        <strong>Test cases</strong> and search for the suite. Check the exit
        code and output where available. For a disputed judgment, use{" "}
        <strong>Judge arena</strong> to compare individual scores. If a verdict
        cites a line, open <strong>View submission</strong> and check the text
        in <strong>Files</strong>.
      </p>
      <p>
        For a completed grade outside the queue, open it in{" "}
        <Link href="/runs">Runs</Link>. If automatic release is off, choose{" "}
        <strong>Run actions</strong> and <strong>Release the grade</strong>. You
        need permission to override grades and a reason of at least eight
        characters.
      </p>
      <h2 id="decision">Choose a response</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">What you found</th>
            <th scope="col">Action</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">A test could not run</th>
            <td>
              Resolve the setup problem. In <strong>Run actions</strong>, choose{" "}
              <strong>Requeue</strong> to start a new run. If the grader
              changed, select <strong>Ignore the step cache</strong> to rerun
              workers. Check the cost estimate before confirming.
            </td>
          </tr>
          <tr>
            <th scope="row">
              The measurements are sound, but the panel missed evidence
            </th>
            <td>
              <strong>Re-judge</strong> asks the panel again and recalculates
              the grade on this run. For a pipeline, use{" "}
              <strong>Requeue</strong>.
            </td>
          </tr>
          <tr>
            <th scope="row">You can establish the correct mark</th>
            <td>
              Use <strong>Override</strong> on the affected criterion and record
              your reasoning.
            </td>
          </tr>
        </tbody>
      </table>
      <h3>Write a correction another reviewer can follow</h3>
      <p>
        In the <Link href="/docs/first-grade">integer exercise</Link>, suppose
        the function adds positive pairs but returns the absolute value for a
        negative sum. If the rubric awards 5 of 10 for partial credit, enter{" "}
        <code>5</code> under <strong>New score</strong>. Give a concrete{" "}
        <strong>Reason</strong> and select <strong>Save</strong>. Enter the
        final criterion score, even if you only need to change it by one point.
      </p>
      <CodeSample label="Example review note">
        {
          "add(2, 3) returns 5, but add(-1, -2) returns 3 instead of -3. The absolute value changes the sign. This matches the 5-point level."
        }
      </CodeSample>
      <p>
        In <strong>Adjustments</strong>, verify the original score, corrected
        score and reason. Corrections can inform judge calibration. Write the
        reason in language the learner can understand. Keep private notes about
        other students out of the explanation.
      </p>

      <h2 id="comparison">Compare runs before release</h2>
      <p>
        In <Link href="/compare">Compare</Link>, choose the earlier run as{" "}
        <strong>Baseline</strong> and the new run as <strong>Comparison</strong>
        . Confirm both learner names, assignments and dates. Expand a criterion
        and read <strong>Evidence by source</strong>. Different timestamps or
        run IDs in <strong>Technical audit</strong> are expected on separate
        runs.
      </p>
      <h3>Check what the learner will see</h3>
      <p>
        Open <strong>Feedback</strong>. Check that the explanation matches the
        final mark and offers a useful next step. For the sign error, ask the
        learner to try adding two negative numbers by hand and compare the
        result with the function’s return value.
      </p>
      <aside>
        <strong>Release publishes the current grade.</strong> If a grade remains
        on hold and you have review permission, open{" "}
        <strong>Run actions</strong>, choose <strong>Release the grade</strong>,
        explain why it is ready and confirm <strong>Release</strong>. Leave it
        on hold if you still need evidence.
      </aside>
      <p>
        Release also publishes any associated feedback report. If your course
        sends grades to another system, check the{" "}
        <Link href="/docs/integrations">delivery settings</Link> before
        releasing.
      </p>
      <h3>If you released the wrong result</h3>
      <p>
        Open <strong>Run actions</strong> and select{" "}
        <strong>Send back for review</strong>. Record what needs checking and
        confirm <strong>Send back</strong>. This hides the grade from the
        learner in GradeLLM. Check any connected gradebook separately because it
        may have received the first score. Verify the correction in both places
        after release.
      </p>
    </>
  );
}

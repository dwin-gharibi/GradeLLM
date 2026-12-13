import CodeSample from "./code-sample";
import Link from "./guide-link";

export function TestDesign() {
  return (
    <>
      <h2 id="define-suite">Choose what the tests should measure</h2>
      <p>
        The <Link href="/docs/first-grade">first exercise</Link> checks whether{" "}
        <code>add(-1, -2)</code> returns −3. A function that always returns −3
        would pass. Add two checks to <strong>Sum two integers</strong> for
        mixed signs and zero.
      </p>
      <p>
        Use an <strong>Instructor</strong> account in a practice workspace with
        automatic release off. A <strong>Grader</strong> can inspect suites.
        Editing them requires <code>rubric.write</code>, and running them
        requires a grading worker with sandbox tests enabled.
      </p>
      <ol>
        <li>
          In <Link href="/settings/tests">Tests</Link>, select{" "}
          <strong>Define a suite</strong>. Enter{" "}
          <code>Mixed signs and zero</code> for <strong>Name</strong> and{" "}
          <code>mixed-and-zero</code> for <strong>Identifier</strong>. Choose a
          unique identifier. It appears in the evidence and stays fixed after
          you save.
        </li>
        <li>
          Set <strong>Assignment</strong> to <strong>Sum two integers</strong>.
          Enter <code>correctness</code> under{" "}
          <strong>Scores which criterion</strong>. This is the criterion’s
          evidence key. Leave the field empty for a diagnostic suite that
          records results without awarding execution points.
        </li>
        <li>
          Keep <strong>Runtime</strong> on <strong>Shell</strong>. Leave{" "}
          <strong>Working directory</strong> and <strong>Setup</strong> empty.
          The example expects <code>solution.py</code> at the top level of the
          submission.
        </li>
      </ol>

      <h2 id="write-cases">Check the output and the return value</h2>
      <p>
        Select <strong>Add a case</strong> twice. Enter the following settings
        and paste the matching command into each <strong>Command</strong> field.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Key</th>
            <th scope="col">What it checks</th>
            <th scope="col">Must be true</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>mixed</code>
            </th>
            <td>Preserves a negative sum</td>
            <td>
              Standard output equals <code>-3</code>
            </td>
            <td>2</td>
          </tr>
          <tr>
            <th scope="row">
              <code>zero</code>
            </th>
            <td>Adding zero preserves the other input</td>
            <td>
              Exit code <code>0</code>
            </td>
            <td>1</td>
          </tr>
        </tbody>
      </table>
      <CodeSample label="Command for mixed">
        {"python -c 'from solution import add; print(add(2, -5))'"}
      </CodeSample>
      <p>
        Enter <code>-3</code> in <strong>Expected</strong>. The command prints
        the return value once. GradeLLM trims surrounding whitespace, so a
        trailing newline is fine. Extra text printed by the learner’s function
        will fail this check.
      </p>
      <CodeSample label="Command for zero">
        {"python -c 'from solution import add; assert add(0, 4) == 4'"}
      </CodeSample>
      <p>
        Keep <strong>Expected exit code</strong> at <code>0</code>. A wrong
        return value fails the assertion. Leave{" "}
        <strong>Stop after the first failure</strong> off so both cases run.
        Select <strong>Define</strong>.
      </p>

      <h2 id="verify-suite">Try a correct answer and a known mistake</h2>
      <ol>
        <li>
          Open the suite’s action menu and choose{" "}
          <strong>Show what will run</strong>. Check both commands, expected
          values and timeouts. This preview doesn’t execute the code.
        </li>
        <li>
          In <Link href="/grade">Grade work</Link>, choose the same assignment,
          rubric and an <strong>Existing submission</strong> from the first
          exercise. Select <strong>Choose judges and tests</strong>.
        </li>
        <li>
          Keep the same judge for both trials. Under{" "}
          <strong>Test suites</strong>, select only{" "}
          <strong>Mixed signs and zero</strong>. Check for{" "}
          <strong>Correctness · Counts toward execution</strong>, then select{" "}
          <strong>Start grading</strong>. Repeat for the other answer.
        </li>
      </ol>
      <p>
        Open <strong>Tests</strong> on each run. Under{" "}
        <strong>Instructor tests</strong>, expect <code>return a + b</code> to
        earn 3 of 3 test points. The version using <code>abs(a + b)</code>{" "}
        returns 3 for the mixed pair and 4 for the zero case. It passes one of
        two cases and earns 1 of 3 test points.
      </p>
      <aside>
        <strong>How much is that worth?</strong> Case points determine the
        suite’s pass ratio. In <strong>Breakdown</strong>, check the execution
        reading and its <Link href="/docs/grading">rubric weight</Link>. If this
        suite supplies all the execution evidence and execution is worth four
        points, one third contributes about 1.33 points before adjustments.
      </aside>

      <h2 id="choose-assertion">
        Decide whether extra output should cost points
      </h2>
      <p>
        Try one more <code>solution.py</code>. This function returns the right
        result for both pairs and prints a debugging message each time.
      </p>
      <CodeSample label="Python · A correct result with extra output">{`def add(a, b):
    print("Adding two integers")
    return a + b`}</CodeSample>
      <p>
        The <code>mixed</code> case sees two lines of output, so it fails. The{" "}
        <code>zero</code> case checks the return value and passes. The score is
        the same as for the sign error, but the evidence calls for a different
        decision.
      </p>
      <ul>
        <li>
          If the question requires exactly one line of output, keep the original
          check. Include that requirement in the assignment and show learners an
          example of the accepted output.
        </li>
        <li>
          If the question only requires a return value, change{" "}
          <strong>Must be true</strong> for <code>mixed</code> to{" "}
          <strong>Exit code</strong>, expect <code>0</code> and use the command
          below. Repeat all three trials before grading the class.
        </li>
      </ul>
      <CodeSample label="Command · Check only the return value">
        {"python -c 'from solution import add; assert add(2, -5) == -3'"}
      </CodeSample>
      <p>
        The two correct functions should now earn all three test points. The
        sign error should still earn one. If you also want to assess debugging
        output, give that requirement its own place in the{" "}
        <Link href="/docs/grading#points">rubric</Link>.
      </p>

      <h2 id="diagnose-tests">Investigate a surprising result</h2>
      <ul>
        <li>
          <strong>Failed.</strong> Expand the case. An import error calls for
          checking the filename and working directory. A wrong value calls for
          tracing the function with the given inputs.
        </li>
        <li>
          <strong>Skipped.</strong> Check for a failed setup command or an
          earlier failure that stopped the suite. Fix the cause and grade the
          saved submission again.
        </li>
        <li>
          <strong>No cases ran.</strong> Check for{" "}
          <code>tests.defined.unavailable</code> in the evidence. An operator
          can <Link href="/docs/sandboxes">check the sandbox</Link>. Leave the
          learner’s work unchanged while you verify the runner.
        </li>
        <li>
          <strong>Held for human review.</strong> A failed{" "}
          <strong>Blocking</strong> case flags a required condition for review.
          A suite edited while the run was waiting can also trigger review.
          Check the reason before you{" "}
          <Link href="/docs/results">release a result</Link>.
        </li>
      </ul>
      <p>
        When you change a test, repeat the trial on both answers before{" "}
        <Link href="/docs/course">grading the class</Link>.
      </p>
    </>
  );
}

export function JudgePanels() {
  return (
    <>
      <h2 id="choose-judges">Find a judge that can read the answer</h2>
      <p>
        Start with a short answer you can score by hand. An{" "}
        <strong>Instructor</strong> can browse judges, try a panel and review
        reliability. A <strong>Grader</strong> can browse the catalogue and
        review existing results. Trying a panel requires the{" "}
        <Link href="/docs/access">permission to start grading runs</Link>.
      </p>
      <ol>
        <li>
          Open <Link href="/judges">Judges</Link> and select{" "}
          <strong>Available only</strong>. Check each model name and whether
          it’s marked <strong>Metered</strong>. A trial can incur charges.
        </li>
        <li>
          For this text exercise, choose a model that can evaluate an
          explanation. The offline <code>heuristic</code> judge can check the
          workflow, but it cannot verify the meaning of a claim. For images or
          video, use the <strong>Multimedia</strong> filter and{" "}
          <Link href="/docs/inputs">inspect the files</Link> first.
        </li>
        <li>
          Select <strong>Try</strong> beside the judge’s name. In{" "}
          <Link href="/judge">Judge anything</Link>, confirm the selected judge.
          To compare opinions, select a second available model.
        </li>
      </ol>

      <h2 id="profiles">Reuse instructions for a particular judge</h2>
      <p>
        Open <Link href="/judges?new=1">Add judge profile</Link>. Select an
        available base judge and a scoring mode. Give the profile a name you
        will recognize, such as “Lab reports”, and describe the evidence you
        want it to cite. Save the profile and open it in{" "}
        <Link href="/judge">Judge anything</Link>.
      </p>
      <p>
        Try the same sample with and without the profile. A profile reuses an
        installed judge. The offline heuristic scores measured signals and
        cannot interpret written instructions. Choose a configured language
        model to test how your instructions affect a verdict.
      </p>
      <p>
        Use <strong>Online models</strong> in <Link href="/judges">Judges</Link>{" "}
        to check which models have credentials. In{" "}
        <strong>Judge anything</strong>, choose{" "}
        <strong>Request a fresh verdict</strong> to test the connection. Read
        the model name and token count alongside the score. A cached reply only
        tells you that a previous request succeeded.
      </p>
      <h2 id="score-sample">Score an answer with a known omission</h2>
      <p>
        Set <strong>Out of</strong> to 5, <strong>Mode</strong> to{" "}
        <strong>Balanced</strong> and <strong>Consensus</strong> to{" "}
        <strong>Mean</strong>. Paste the two samples into their matching fields.
      </p>
      <CodeSample label="Criterion">
        {
          "Library visits rose from 120 in April to 150 in May.\nAward 2 points for the increase in visits, 2 for the\npercentage increase and 1 for explicitly identifying\nApril’s 120 visits as the denominator. Cite the words\nthat earned each point."
        }
      </CodeSample>
      <CodeSample label="Content">
        {"The library recorded 30 more visits in May, a 25% increase."}
      </CodeSample>
      <p>
        A human reading of this rule gives 4 of 5. The answer gets both figures
        right but leaves the denominator implicit. Select{" "}
        <strong>Judge it</strong>. A judge that gives full credit should be able
        to point to the required explanation in the learner’s words.
      </p>
      <p>
        Repeat with this sentence added to <strong>Content</strong>. Keep the
        panel and scoring settings unchanged.
      </p>
      <CodeSample label="Sentence to add">
        {"I divided the increase of 30 by April’s 120 visits to get 0.25."}
      </CodeSample>
      <p>
        This version meets all five points. If a judge treats both versions
        alike, open <strong>Guidance and seed</strong>. In{" "}
        <strong>Guidance</strong>, ask it to quote the denominator from the
        answer before awarding the final point. Try both versions again.
      </p>

      <h2 id="calibrate">Test a plausible wrong answer</h2>
      <p>
        Replace the answer with this third version. It uses the right numbers
        and includes a calculation, so a judge that rewards detail without
        checking the arithmetic may overestimate it.
      </p>
      <CodeSample label="Content · Wrong denominator">
        {
          "Visits rose by 30. I divided 30 by May’s 150 visits to get a 20% increase."
        }
      </CodeSample>
      <p>
        Give two points for the increase in visits. The percentage is wrong, and
        the answer names May as the baseline. A human applying the rule would
        give 2 of 5. Compare each judge with the three reference scores before
        choosing a panel.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">If the judge gives…</th>
            <th scope="col">Check its reasoning</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">5 for the first answer</th>
            <td>
              Did it infer a denominator the learner never named? Ask for a
              quotation from the answer for the final point.
            </td>
          </tr>
          <tr>
            <th scope="row">4 for the revised answer</th>
            <td>
              Does it accept “April’s 120 visits” as identifying the baseline
              even without the word “denominator”? Clarify which explanations
              earn credit.
            </td>
          </tr>
          <tr>
            <th scope="row">0 for the third answer</th>
            <td>
              Did it discard the correct increase of 30? Ask it to score each
              part independently and add the three amounts.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Rerun the same three answers with one change to the instructions. Keep
        the judge, scoring mode and seed fixed. Save a{" "}
        <Link href="#profiles">judge profile</Link> if the revised guidance
        works across examples. The{" "}
        <Link href="/docs/api-workflow">Python client walkthrough</Link> uses
        the first answer to demonstrate a recorded run.
      </p>

      <h2 id="read-consensus">Trace a disagreement to its source</h2>
      <p>
        Select a bar under <strong>Individual scores</strong> to isolate one
        judge’s reasoning. The total still includes every response. Check any{" "}
        <strong>Citations</strong> against the learner’s answer, then select{" "}
        <strong>Show all judges</strong> to compare explanations.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Consensus</th>
            <th scope="col">For scores of 2, 4 and 5</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Mean</th>
            <td>
              Each response counts equally. The displayed score is 3.7 of 5.
            </td>
          </tr>
          <tr>
            <th scope="row">Median</th>
            <td>The middle score is 4 of 5. Inspect why one judge gave 2.</td>
          </tr>
          <tr>
            <th scope="row">Lowest or Highest</th>
            <td>
              In Judge anything, Lowest returns 2 and Highest returns 5. Use
              these to examine the two extremes.
            </td>
          </tr>
          <tr>
            <th scope="row">Weighted by confidence</th>
            <td>
              More confident responses carry more weight. You need each judge’s
              confidence to reproduce the total.
            </td>
          </tr>
        </tbody>
      </table>
      <aside>
        <strong>Count the responses.</strong> One response cannot establish
        agreement. Look for failed, refused or unavailable judges. Clear{" "}
        <strong>Available only</strong> in <Link href="/judges">Judges</Link> to
        read the reason for an unavailable model. Select{" "}
        <strong>Refresh</strong> after the issue is resolved. If a provider
        needs configuration, ask a workspace manager to check the{" "}
        <Link href="/docs/gateway">model gateway</Link>.
      </aside>

      <h2 id="apply-panel">Use the panel on a recorded submission</h2>
      <p>
        The trial leaves the learner’s grade unchanged. In{" "}
        <Link href="/rubrics">Rubrics</Link>, open{" "}
        <strong>Judging &amp; review</strong>. Under{" "}
        <strong>Combine judge scores</strong>, choose a supported method and
        verify it on the same example. Set the confidence and disagreement
        thresholds for human review. Save the rubric and select that version in{" "}
        <Link href="/grade">Grade work</Link>.
      </p>
      <p>
        Choose the submission, then check <strong>Judge panel</strong> under{" "}
        <strong>Judges &amp; tests</strong>. Select the intended models before
        starting. Workspace managers can set default members and the maximum
        panel size in{" "}
        <Link href="/settings/configuration?section=judges">Judge panels</Link>.
      </p>

      <h2 id="check-reliability">Check performance against corrections</h2>
      <p>
        After instructors <Link href="/docs/results">correct scores</Link>, open{" "}
        <strong>Reliability</strong> in <Link href="/judges">Judges</Link>. This
        view requires <code>analytics.read</code>. Search for the criterion key
        and sort by <strong>Most samples</strong>. The row marked <code>*</code>{" "}
        combines criteria for that judge and model.
      </p>
      <p>
        <strong>MAE</strong> is the mean absolute difference between the judge’s
        score and the instructor’s correction on a scale of zero to one. An MAE
        of 0.10 corresponds to half a point on a five-point criterion. Check{" "}
        <strong>Tendency</strong> for a pattern of generous or harsh scores.
        Review several corrected examples before changing the panel, especially
        when a model has few samples.
      </p>
    </>
  );
}

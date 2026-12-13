import Link from "./guide-link";

export function CompareGuide() {
  return (
    <>
      <h2 id="pair">Choose two runs that answer the same question</h2>
      <p>
        A learner asks why a second evaluation earned fewer points. Start by
        checking whether the work changed, the grading setup changed or the same
        evidence received a different interpretation.
      </p>
      <p>
        Under <strong>Analysis</strong>, open{" "}
        <Link href="/compare">Compare</Link>. You need <code>run.read</code> to
        inspect both timelines. With <code>submission.read</code>, you can also
        see learner and assignment labels and open the original work.
      </p>
      <ol>
        <li>
          Choose the earlier run under <strong>Baseline</strong> (A) and the
          result in question under <strong>Comparison</strong> (B). Check the
          dates and the last six characters of each run ID. Select{" "}
          <strong>Load older runs</strong> if necessary.
        </li>
        <li>
          Verify the suggested pair. For a rerun, look for{" "}
          <strong>Same submission</strong>. For a revised attempt, expect{" "}
          <strong>Different submissions</strong> and confirm the learner,
          assignment and attempt on each side with <strong>Open run</strong>.
        </li>
        <li>
          Wait until both runs have grades before comparing totals. A missing
          grade could mean that work is still in progress or that a check
          failed. Open the run to find out which.
        </li>
      </ol>
      <p>
        To check consistency across learners, use the same assignment, rubric
        version and test selection. Compare each response with the stated
        criteria. Keep other learners’ names and submissions out of feedback.
      </p>

      <h2 id="scale">Read the direction and units of the change</h2>
      <p>
        Compare subtracts A from B. <strong>Swap runs</strong> reverses that
        direction and changes which run you can correct. When the maximum points
        differ, GradeLLM compares each score as a share of its maximum.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Baseline A</th>
            <th scope="col">Comparison B</th>
            <th scope="col">What changed</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>16 of 20</td>
            <td>14 of 20</td>
            <td>B earned 2 fewer points on the same scale.</td>
          </tr>
          <tr>
            <td>16 of 20</td>
            <td>36 of 40</td>
            <td>
              The score rose from 80% to 90%, a gain of 10 percentage points
              (pp).
            </td>
          </tr>
          <tr>
            <td>16 of 20</td>
            <td>32 of 40</td>
            <td>
              Both earned 80%. Check whether the criteria and their weights
              still describe the same skills.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="criteria">Find the criterion that explains the difference</h2>
      <p>
        Under <strong>Criterion scores</strong>, check the rubric versions above
        the rows. Use <strong>Changed scores only</strong> when it appears. The
        filter includes changes to point scales and missing scores. Clear it to
        check whether gains in one criterion offset losses in another.
      </p>
      <p>
        GradeLLM pairs scores by criterion key. <strong>A only</strong> or{" "}
        <strong>B only</strong> means one side lacks a matching score. A
        criterion may have changed keys between versions. Check the instructions
        and available points before treating a difference as lost credit.
      </p>
      <p>
        Expand the criterion. Read the confidence, any review reason, penalties
        and bonuses. In <strong>Evidence by source</strong>, compare the ratios
        and observation counts. A lower test ratio is a reason to inspect the
        cases. A lower confidence value tells you how certain the assessment
        was. It does not say how many points to deduct.
      </p>

      <h2 id="observations">Trace a score back to the work</h2>
      <p>
        Suppose Correctness fell from 8 to 6 points. In{" "}
        <strong>Observations</strong>, look for the affected test or file. Use
        the search field on longer lists. Select <strong>Show unchanged</strong>{" "}
        to check whether both runs recorded the same successful cases as well as
        the failures.
      </p>
      <ol>
        <li>
          Open B and read the test output. A wrong return value and a timeout
          require different follow-up. Check whether the test ran to completion.
        </li>
        <li>
          Open A and look for the same case. If only B recorded it, check the
          selected tests before attributing the lower score to a code change.
        </li>
        <li>
          On each run, choose <strong>View submission</strong> and inspect the
          relevant file. In <Link href="/evidence">Evidence</Link>, select the
          run and search for the test name or file path to see related
          observations.
        </li>
      </ol>
      <p>
        GradeLLM matches observations by key, file, criterion and source. It
        pairs repeated entries in recorded order and checks their summaries,
        severity and confidence. Open the full run for the underlying output
        when similar summaries could conceal different causes.
      </p>
      <h3>When the same case appears only on one side</h3>
      <p>
        Suppose run A reports a passing empty-input case and run B shows no
        corresponding result. Search both timelines for the suite slug. Look for
        a setup failure or a changed suite in B. Check the producer version too.
        A change in source can leave two separate rows for the same question.
        Use the{" "}
        <Link href="/docs/evidence#missing">missing evidence checklist</Link>{" "}
        before treating the gap as a regression.
      </p>

      <h2 id="audit">Check what changed between evaluations</h2>
      <p>
        Under <strong>Grading setup</strong>, review the recorded rubric,
        judges, workers and selected tests. Expand{" "}
        <strong>Technical audit</strong> for file hashes, settings and IDs.
        Different timestamps and run IDs are expected. A changed file hash means
        the file contents differ, even when the path is the same.
      </p>
      <p>
        If both the rubric and the tests changed, this pair alone cannot isolate
        the effect of either change. Evaluate a saved practice submission with
        one change at a time. For a wider check,{" "}
        <Link href="/docs/pipelines#comparison">compare pipeline versions</Link>{" "}
        across several submissions with instructor scores.
      </p>

      <h2 id="correction">Correct a score on the intended run</h2>
      <p>
        The inline form changes <strong>run B</strong> and requires{" "}
        <code>run.override</code>. If a test timed out and you lack enough
        evidence to determine the score, investigate the failed check first.
        Leave the grade under review while the cause is unresolved.
      </p>
      <ol>
        <li>
          Expand the affected criterion, confirm the learner under{" "}
          <strong>Correct B</strong> and choose <strong>Override</strong>.
        </li>
        <li>
          Enter the full <strong>New score</strong> for this criterion. To
          restore two points to a score of 6, enter 8. Give a{" "}
          <strong>Reason</strong> another reviewer can verify against the work.
        </li>
        <li>
          <strong>Feed this correction back into judge calibration</strong>{" "}
          starts enabled. Turn it off for a one-time exception, then select{" "}
          <strong>Apply correction</strong>.
        </li>
        <li>
          Open B again. Verify the total, the recorded change under{" "}
          <strong>Adjustments</strong> and the learner’s feedback. Follow the{" "}
          <Link href="/docs/results">review and release process</Link> before
          sharing the corrected result.
        </li>
      </ol>
    </>
  );
}

export function IntegrityGuide() {
  return (
    <>
      <h2 id="window">Choose the assignment and recent runs</h2>
      <p>
        Under <strong>Analysis</strong>, open{" "}
        <Link href="/integrity">Integrity</Link> to investigate files shared
        across submissions. Open <Link href="/flags">Red flags</Link> to review
        individual findings, including authorship signals and activity during
        grading. A match tells you where to look. Establish what the assignment
        allowed before drawing a conclusion about a learner.
      </p>
      <p>
        Instructors and graders can normally review submissions and decide
        flags. Viewers can inspect evidence. The assignment list requires{" "}
        <code>rubric.read</code> or <code>submission.write</code>. Reading
        groups requires both <code>submission.read</code> and{" "}
        <code>run.read</code>. The assignment summary also requires{" "}
        <code>analytics.read</code>. Check{" "}
        <Link href="/docs/access">workspace access</Link> if a view is missing.
      </p>
      <ol>
        <li>
          Select the <strong>Assignment</strong>. Verify the title before
          interpreting any counts.
        </li>
        <li>
          Choose the 20, 50 or 100 most recent runs. The default is 50. Runs
          include repeated evaluations, so this number can differ from the
          number of learners.
        </li>
        <li>
          Compare <strong>Groups found</strong> with{" "}
          <strong>Submissions involved</strong>. The latter includes work
          referenced by a match outside the selected window. When available,{" "}
          <strong>Assignment findings</strong> covers the wider assignment.
        </li>
      </ol>
      <p>
        Changing the window reads existing findings. It does not rescan files. A
        later submission can introduce a match that an earlier run could never
        have seen. An empty view only describes the runs and evidence available
        for this check.
      </p>

      <h2 id="groups">Separate shared materials from learner contributions</h2>
      <p>
        Start with <strong>Most frequently matched files</strong>. If the
        instructor distributed a test fixture or template, compare its original
        contents with the reported match. Check resubmissions by the same
        learner and permitted group work before comparing people.
      </p>
      <p>
        Read <strong>Members</strong> and <strong>Shared files</strong>{" "}
        together. Groups connect submissions through individual matches. If A
        and B share a fixture and B and C share a diagram, all three can appear
        together. You still need evidence of a direct match between A and C. A
        member marked <strong>named by a match</strong> came from another
        submission’s finding.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Finding</th>
            <th scope="col">How to check it</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Identical file</th>
            <td>
              The file contents match byte for byte. Compare the path and
              contents with the starter project. One identical file can account
              for the label on a whole group.
            </td>
          </tr>
          <tr>
            <th scope="row">Similar code or writing</th>
            <td>
              Inspect the matching passages. Short standard solutions,
              prescribed interfaces and supplied text can explain overlap.
              Identify which parts learners wrote independently.
            </td>
          </tr>
          <tr>
            <th scope="row">Similar images</th>
            <td>
              Check the source image, allowed assets and required edits. Visual
              similarity alone cannot identify the author.
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="signals">Read the signals behind one flag</h2>
      <ol>
        <li>
          Select <strong>Review flags</strong>. This opens the workspace queue.
          Search again by assignment, learner or finding and choose a{" "}
          <strong>Flag reason</strong>. The summary counts cover the workspace.
        </li>
        <li>
          In <strong>Awaiting review</strong>, expand{" "}
          <strong>Review signals</strong> when available. Check the paths,
          reported details and line numbers. The flag keeps up to 20 supporting
          entries.
        </li>
        <li>
          Select <strong>Read the submission</strong> to open the run. Choose{" "}
          <strong>View submission</strong> for the work itself. In{" "}
          <Link href="/evidence">Evidence</Link>, select that run, set{" "}
          <strong>Kind</strong> to <code>violation</code> and search for the
          reported file or finding. Clear filters to check surrounding evidence.
        </li>
      </ol>
      <p>
        The displayed percentage can come from a detector score, the strongest
        similarity match or a value assigned to a severity level. It cannot tell
        you the probability that a learner broke a rule. Scores from different
        categories also measure different things.
      </p>
      <p>
        For <strong>Likely model-written</strong>, check any cited writing
        patterns or image provenance against drafts, permitted editing tools and
        the learner’s explanation. A careful writer can trigger the same
        signals. Missing metadata can leave an image unassessed. Never base an
        authorship decision on a detector score alone.
      </p>
      <p>
        For <strong>Text aimed at the grader</strong>, read the surrounding
        passage. The learner may be quoting a prompt as part of the exercise.
        For <strong>Suspicious runtime behaviour</strong>, check the assignment
        requirements and execution record before attributing intent.
      </p>

      <h2 id="decision">Record a decision another reviewer can verify</h2>
      <p>
        Reading flags requires <code>run.read</code>. Select{" "}
        <strong>Decide</strong> with <code>run.override</code> to resolve an
        open flag. If information is missing, choose <strong>Cancel</strong> and
        follow your course’s review procedure. Give the learner a chance to
        explain the work privately.
      </p>
      <ul>
        <li>
          <strong>Dismiss as noise</strong> when a supplied file or other benign
          pattern explains the signal.
        </li>
        <li>
          <strong>Clear</strong> when the evidence supports the learner’s
          authorship. This option is selected initially. Verify your choice
          before confirming.
        </li>
        <li>
          <strong>Uphold</strong> when corroborating evidence supports the
          concern under the course rules. Explain the evidence in{" "}
          <strong>What you looked at</strong>. GradeLLM requires a note for this
          decision.
        </li>
      </ul>
      <h3>Example note for a dismissed match</h3>
      <blockquote>
        Both submissions contain the same <code>fixtures.csv</code>. I checked
        it against the file distributed with the assignment. The contents match
        the supplied file, and the reported overlap is confined to that file.
        The exercise required learners to leave it unchanged.
      </blockquote>
      <p>
        Confirm using the button with the selected decision’s name. Open{" "}
        <strong>Everything</strong> to verify the recorded outcome. Keep notes
        specific to the work and avoid identifying other learners.
      </p>

      <h2 id="holds">Verify the grade and release status separately</h2>
      <p>
        An open blocking flag can prevent automatic release. Resolving a flag
        records a decision and an audit entry. It does not change the points,
        publish feedback or place a new hold on the grade. Other policy checks
        may still prevent release after a flag is cleared.
      </p>
      <p>
        For example, you cleared a shared-file flag after verifying a starter
        template, but the grade remains private. Ask the workspace manager to
        check the <Link href="/docs/policies#release">release policy</Link>.
        Record any remaining hold, such as a confidence floor or release delay,
        separately from the resolved integrity finding.
      </p>
      <p>
        Open the run and check the actual release status. If review should
        continue, leave an unpublished grade unreleased. For an already released
        result, an authorized reviewer can select <strong>Run actions</strong>{" "}
        and <strong>Send back for review</strong> with a reason. Check any
        connected gradebook separately. Earlier deliveries may still be visible
        there.
      </p>
      <p>
        Before <Link href="/docs/results">releasing a grade</Link>, check all
        remaining flags, adjustments and learner-facing feedback. An instructor
        can release manually, so verify the evidence even when a release button
        is available.
      </p>
    </>
  );
}

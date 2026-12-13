import Link from "./guide-link";
import { GuideDirectory } from "./directory";
import { GuidePage, guideMetadata } from "./guide-page";

export const metadata = guideMetadata("");

export default function Introduction() {
  return (
    <GuidePage slug="">
      <GuideDirectory />
      <h2 id="paths">Find a starting point for your role</h2>
      <ul>
        <li>
          <strong>Teaching a class.</strong>{" "}
          <Link href="/docs/class-setup">Set up a practice class</Link>, then{" "}
          <Link href="/docs/grading">divide the points</Link> and{" "}
          <Link href="/docs/policies">check the release rules</Link> before
          students submit.
        </li>
        <li>
          <strong>Submitting work.</strong>{" "}
          <Link href="/docs/learners">Find your assignment</Link> and keep the
          submission receipt. If a page or notebook output is missing, use the{" "}
          <Link href="/docs/file-checks">file inspection guide</Link>.
        </li>
        <li>
          <strong>Reviewing a grade.</strong>{" "}
          <Link href="/docs/evidence">Trace a deduction</Link>,{" "}
          <Link href="/docs/compare">compare attempts</Link> and{" "}
          <Link href="/docs/results">check the feedback before release</Link>.
        </li>
        <li>
          <strong>Connecting a service.</strong> Start with a{" "}
          <Link href="/docs/api-workflow">Python client</Link> or use the{" "}
          <Link href="/docs/connectors">connector directory</Link> to verify
          both ends of a transfer.
        </li>
        <li>
          <strong>Running the platform.</strong>{" "}
          <Link href="/docs/deployment#choose">Choose a hosting option</Link>{" "}
          and <Link href="/docs/release">check a complete grading cycle</Link>{" "}
          before opening access.
        </li>
      </ul>
      <h2 id="workflow">How grading works</h2>
      <p>
        An <strong>assignment</strong> describes the question. Its{" "}
        <strong>rubric</strong> assigns points to criteria such as accuracy,
        reasoning and presentation. Each time a learner hands in work, GradeLLM
        records a <strong>submission</strong>.
      </p>
      <p>
        When you grade a submission, GradeLLM starts a <strong>run</strong>. A
        run gathers evidence from the files, tests and judges you chose. You can
        run another evaluation on the same work without using a new learner
        attempt.
      </p>
      <aside>
        <strong>For example</strong>
        <p>
          A solution passes 9 of 10 cases. Correctness earns 45 of 50 points.
          Efficiency earns 30 and documentation earns 17. The final mark is 92
          of 100. <Link href="#sample-grade">Explore this sample</Link> and
          select a criterion to see the reason for each deduction.
        </p>
      </aside>
      <h2 id="reviewers">When does an agent help?</h2>
      <p>
        For a known input and expected result, use a{" "}
        <Link href="/docs/tests">repeatable test</Link>. For a question that
        requires reading several files, define a reviewer with a narrow brief
        and <Link href="/docs/extensions">specific tools</Link>. See{" "}
        <Link href="/docs/agents#live-example">four recorded judgments</Link> to
        learn how tool findings support a score and when a human should check
        it.
      </p>
      <h2 id="release">Who sees the result?</h2>
      <p>
        Instructors can{" "}
        <Link href="/docs/results">inspect or correct a score</Link> before
        release. A completed run can still be private. Check the assignment’s
        release policy before enabling automatic delivery to a gradebook.
      </p>
    </GuidePage>
  );
}

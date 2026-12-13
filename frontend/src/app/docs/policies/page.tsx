import { GuidePage, guideMetadata } from "../guide-page";
import Link from "../guide-link";

export const metadata = guideMetadata("policies");

export default function Page() {
  return (
    <GuidePage slug="policies">
      <h2 id="layers">Find the setting that controls an assignment</h2>
      <p>
        Open{" "}
        <Link href="/settings/configuration">Settings → Configuration</Link>{" "}
        with <code>tenant.manage</code>. Under{" "}
        <strong>Apply settings to</strong>, select the assignment you want to
        investigate. Use <strong>Find a setting</strong> to search across
        sections. Turn on <strong>Show field IDs</strong> to see the exact path,
        source and available numeric limits.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Source</th>
            <th scope="col">When the value applies</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Deployment default</th>
            <td>
              The installation supplies this value wherever the workspace and
              assignment leave it unchanged.
            </td>
          </tr>
          <tr>
            <th scope="row">Workspace default</th>
            <td>
              The workspace has saved its own value. Every assignment that
              inherits the field follows subsequent workspace changes.
            </td>
          </tr>
          <tr>
            <th scope="row">Set by the assignment</th>
            <td>
              A saved exception takes precedence for this assignment while
              assignment overrides are enabled. Other fields still inherit their
              defaults.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Select <strong>Overrides</strong> to see the fields saved at the
        selected level. A field can have an explicit override even when its
        value matches the current default. Lists such as a judge panel replace
        the inherited list in full. Check every member before saving.
      </p>
      <aside>
        Quotas, integrations, notifications, data retention and workspace
        appearance live under <strong>Workspace defaults</strong>. If the
        assignment selector is locked, save or discard pending edits and check{" "}
        <code>governance.assignment-overrides</code> under{" "}
        <strong>Feature flags</strong>.
      </aside>

      <h2 id="example">Allow one revision on a practice assignment</h2>
      <p>
        Suppose the workspace allows three attempts. For the practice lab you
        want an initial submission and one revision, at least ten minutes apart.
        Leave every other assignment on its present policy.
      </p>
      <ol>
        <li>
          Choose the practice lab under <strong>Apply settings to</strong>.
          Verify its title and slug, then open <strong>Grade policies</strong>.
        </li>
        <li>
          Set <strong>Maximum attempts</strong> to <strong>2</strong> and{" "}
          <strong>Wait between attempts</strong> to <strong>10</strong> minutes.
          Check <strong>Accept new attempts after release</strong>. If it is
          off, a published grade can close revisions before the second attempt.
        </li>
        <li>
          Select <strong>Review 2 changes</strong> if both fields changed.
          Compare <strong>Saved</strong> and <strong>Proposed</strong>. Choose{" "}
          <strong>Undo</strong> beside any unintended change.
        </li>
        <li>
          Return to editing and select <strong>Check</strong>. Resolve any
          errors and read the warnings. Enter a{" "}
          <strong>Reason for change</strong> of at least four characters, such
          as “Practice lab allows one revision after a ten-minute review”, then
          select <strong>Save</strong>.
        </li>
        <li>
          Reopen the lab and inspect <strong>Overrides</strong>. Confirm a
          second assignment still follows the workspace setting. Verify the
          behavior using a practice student account with no earlier attempts.
        </li>
      </ol>
      <p>
        The first accepted submission counts toward the limit. A student who
        submits at 09:00 can try again at 09:10 if the other rules allow it.
        Saving a new limit preserves earlier attempts. Staff submissions and
        imports follow separate intake paths, so a successful staff upload
        cannot verify the student restriction.
      </p>

      <h2 id="release">Diagnose a grade that stayed private</h2>
      <ol>
        <li>
          Check <strong>Release grades automatically</strong> for the specific
          assignment. When this is off, follow the{" "}
          <Link href="/docs/results">manual review and release process</Link>.
        </li>
        <li>
          Under <strong>Workspace defaults</strong>, check the{" "}
          <code>governance.auto-release</code> feature flag. Automatic release
          requires both this switch and the effective grade policy.
        </li>
        <li>
          Check the grade’s confidence, reviewer disagreement, release delay and
          open <Link href="/docs/integrity#holds">blocking flags</Link>. A
          minimum confidence of <code>0.85</code> means 85% confidence. A grade
          of 90 out of 100 can still fall below that confidence floor.
        </li>
      </ol>
      <aside>
        Feature switches take effect immediately across the workspace. Turning
        off assignment overrides suspends every saved assignment exception.
        Turning the flag back on restores their effect. For a single exception,
        change the field on that assignment instead.
      </aside>

      <h2 id="history">Review a change before rolling it back</h2>
      <p>
        In <strong>Workspace defaults</strong>, select <strong>History</strong>.
        Find the version marked <strong>current</strong> and check the actor,
        timestamp and reason for the change. Select{" "}
        <strong>Compare with current</strong> on an earlier version to inspect
        the difference from that version to today’s settings.
      </p>
      <p>
        Use <strong>Export</strong> to keep a copy of the saved workspace
        overrides as YAML. The export leaves out unsaved edits, deployment
        defaults, assignment exceptions and feature switches. Record those
        separately when investigating a change in behavior.
      </p>

      <h2 id="restore">Repair the smallest affected scope</h2>
      <ul>
        <li>
          <strong>Unsaved change.</strong> Choose <strong>Undo edit</strong> on
          the field or <strong>Discard</strong> to drop the entire draft.
        </li>
        <li>
          <strong>One saved exception.</strong> Choose the affected scope and
          select <strong>Use the inherited value instead</strong> on the field.
          Check the inherited value in parentheses, add a reason and save. The
          field now follows future parent changes.
        </li>
        <li>
          <strong>Several workspace changes.</strong> After comparing versions,
          select <strong>Restore</strong> only if you want every override from
          that version. A successful restore takes effect immediately and
          creates a new workspace version. If a referenced grader profile is no
          longer active, review its replacement before retrying.
        </li>
        <li>
          <strong>Known YAML backup.</strong> Choose <strong>Import</strong>,
          paste the complete saved configuration and enter a reason. Import
          replaces all workspace overrides. A short fragment can remove
          unrelated settings.
        </li>
      </ul>
      <p>
        Recheck the effective field on the affected assignment. If the issue
        changed a score, inspect the original{" "}
        <Link href="/docs/evidence">evidence</Link> and{" "}
        <Link href="/docs/compare">compare a fresh evaluation</Link>. Restoring
        settings leaves previously published grades in place.
      </p>
    </GuidePage>
  );
}

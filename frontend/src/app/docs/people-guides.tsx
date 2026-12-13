import Link from "./guide-link";

export function LearnerGuide() {
  return (
    <>
      <h2 id="find-your-assignment">Find the right assignment</h2>
      <p>
        <Link href="/signin">Sign in</Link> with the account your instructor
        added to the course workspace. For a new local account, choose{" "}
        <strong>Forgotten your password?</strong> if available and enter the
        email address your instructor used. If password recovery is disabled,
        ask your instructor how to sign in. Creating a workspace starts a
        separate class space.
      </p>
      <p>
        Open <Link href="/assignments">Assignments</Link>. Search for the title
        or assignment code and select the title. Check the deadline and read the{" "}
        <strong>Assignment brief</strong> for required names, file types and
        instructions. Keep a copy of your work.
      </p>

      <h2 id="submit-files">Hand in a diagram and a written answer</h2>
      <p>
        Suppose the assignment asks you to draw a four-worker queue and explain
        what happens when a fifth job arrives. Your instructor wants a diagram
        named <code>queue.png</code> and a short note in{" "}
        <code>notes/design.md</code>. You can hand in both in one attempt.
      </p>
      <ol>
        <li>
          Open <Link href="/submissions">Submissions</Link> and choose{" "}
          <strong>Add a submission</strong>. Select the correct{" "}
          <strong>Assignment</strong> inside the form. GradeLLM uses your
          signed-in student account to identify your work.
        </li>
        <li>
          Under <strong>Upload files</strong>, select <code>queue.png</code>. If
          all your answers are already files, you can select several together.
        </li>
        <li>
          In the file path field, enter <code>notes/design.md</code>. Paste your
          explanation in the box below it. Include both a path and text for each
          pasted file. Use <strong>Add another file</strong> for another pasted
          answer.
        </li>
        <li>
          Check the assignment and both file names. Select{" "}
          <strong>Submit</strong> once and wait for the receipt.
        </li>
      </ol>
      <aside>
        <strong>Check the receipt.</strong> For the first attempt in this
        example, expect “Submission received. Attempt 1 includes 2 files.” That
        confirms the hand-in. Your instructor controls grading and release.
      </aside>

      <h2 id="verify-attempt">Check what arrived before submitting again</h2>
      <p>
        Find the assignment in <Link href="/submissions">Submissions</Link>.
        Open the row with the matching attempt number and time. Under{" "}
        <strong>Explore this submission</strong>, choose <strong>Files</strong>{" "}
        and check for both paths. Open <strong>Submission details</strong> to
        confirm the submission time and file count.
      </p>
      <p>
        If revisions are allowed, submit the complete revised set together. Each
        new hand-in creates another attempt. Confirm with your instructor which
        attempt will count.
      </p>
      <h3>One submission can have several grades</h3>
      <p>
        If your instructor grades the same files again after correcting a test,
        the new result belongs to the original attempt. Open{" "}
        <strong>Grading history</strong> on that attempt. If you uploaded a
        revised diagram yourself, look for a separate attempt instead. When
        asking about a discrepancy, include the attempt number and the file path
        so your instructor checks the right version.
      </p>

      <h2 id="read-feedback">Read a released grade</h2>
      <ol>
        <li>
          Open the attempt and choose <strong>View grade</strong>. For earlier
          published results on the same attempt, use{" "}
          <strong>Grading history</strong>. <Link href="/runs">Runs</Link> also
          lists your released results.
        </li>
        <li>
          Check your score and the possible points. Read the{" "}
          <strong>Summary</strong> and any <strong>Adjustments</strong>, such as
          a late deduction.
        </li>
        <li>
          Look for <strong>What cost marks</strong> and{" "}
          <strong>Suggestions</strong>. If the feedback says the waiting job is
          missing, compare your diagram with your written explanation. Use{" "}
          <strong>View submission</strong> to reopen the files you handed in.
        </li>
      </ol>

      <h2 id="submission-help">Resolve a hand-in problem</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Problem</th>
            <th scope="col">Next step</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">The assignment is missing</th>
            <td>
              Check the workspace and clear any assignment filters. Ask your
              instructor to verify the assignment code and your membership. For
              account problems, see{" "}
              <Link href="/docs/troubleshooting#sign-in">sign-in help</Link>.
            </td>
          </tr>
          <tr>
            <th scope="row">Submit is unavailable</th>
            <td>
              Select an assignment and upload a file or complete both fields for
              a pasted file. If the form is missing, ask the course team to
              check your Student role.
            </td>
          </tr>
          <tr>
            <th scope="row">The connection dropped</th>
            <td>
              Reopen Submissions and look for the attempt before retrying. If
              there is a waiting period, follow the time shown. Contact the
              instructor if attempts are exhausted or closed after release.
            </td>
          </tr>
          <tr>
            <th scope="row">No result has been released</th>
            <td>
              Keep the receipt. If the announced release date has passed,
              privately send your instructor the assignment, attempt number and
              submission time.
            </td>
          </tr>
        </tbody>
      </table>
    </>
  );
}

export function AccessGuide() {
  return (
    <>
      <h2 id="choose-roles">Choose a role for each person</h2>
      <p>
        Select the workspace you manage. Open{" "}
        <Link href="/settings/access">Settings → Members &amp; API keys</Link>.
        Under <strong>What each role can do</strong>, search by action or
        permission ID. Try <code>run.override</code> to see who can change a
        score and release a grade.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Default role</th>
            <th scope="col">What it allows</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Student</th>
            <td>
              Submit work, see personal attempts and read released results.
            </td>
          </tr>
          <tr>
            <th scope="row">Viewer</th>
            <td>
              Read rubrics, submissions and grading results across the
              workspace.
            </td>
          </tr>
          <tr>
            <th scope="row">Grader</th>
            <td>
              Review the class’s work, override scores and release grades.
            </td>
          </tr>
          <tr>
            <th scope="row">Instructor</th>
            <td>
              Manage rubrics and assignments, submit work, start runs, review
              grades and see analytics.
            </td>
          </tr>
          <tr>
            <th scope="row">Service account</th>
            <td>
              Submit and read work, start runs and read results. Issuing a
              service key separately lets you narrow its permissions.
            </td>
          </tr>
          <tr>
            <th scope="row">Admin</th>
            <td>
              Manage members, scoped service keys and integrations in addition
              to instructor tasks.
            </td>
          </tr>
          <tr>
            <th scope="row">Owner</th>
            <td>
              Full workspace access, including granting ownership and issuing
              unrestricted keys.
            </td>
          </tr>
        </tbody>
      </table>
      <aside>
        <strong>Choose Student for a learner.</strong> The Add member form
        initially selects Viewer, which exposes other learners’ submissions and
        grades. Check the permission preview before adding anyone.
      </aside>

      <h2 id="add-members">Bring a class into the workspace</h2>
      <ol>
        <li>
          Choose <strong>Add member</strong>. Enter the learner’s email, select{" "}
          <strong>Student</strong> under <strong>Role</strong> and choose{" "}
          <strong>Add</strong>. Search for the email to verify the saved role.
        </li>
        <li>
          Send the learner the workspace name,{" "}
          <Link href="/signin">sign-in page</Link> and{" "}
          <Link href="/docs/learners">hand-in guide</Link>. Adding a member
          creates access without sending an invitation email.
        </li>
        <li>
          Existing users can use their current account. For a new local account,
          the learner can choose <strong>Forgotten your password?</strong> to
          set a first password. This requires password recovery and working
          email delivery. If the link is missing, check{" "}
          <Link href="/docs/deployment#access">platform sign-in settings</Link>{" "}
          with the deployment administrator.
        </li>
      </ol>
      <p>
        For a teaching assistant who reviews exceptions, choose{" "}
        <strong>Grader</strong> if they can publish results. Choose{" "}
        <strong>Instructor</strong> if they must also start grading runs or
        revise rubrics.
      </p>

      <h2 id="verify-student">Check access before opening the course</h2>
      <ol>
        <li>
          In a practice workspace, add two separate student accounts. Use
          separate browser profiles so that each session stays signed in as the
          intended person. Keep the administrator session separate.
        </li>
        <li>
          Use a practice assignment with manual release. Have each student
          submit a distinct file. Confirm that each account sees only its own
          receipt and files. Grade both attempts and release just one. Verify
          that only the intended student sees the released result.
        </li>
        <li>
          If the course allows revisions, test the{" "}
          <Link href="/docs/policies#example">attempt policy</Link> from a
          student account. An administrator can submit work on someone’s behalf
          without encountering the same restrictions.
        </li>
      </ol>
      <aside>
        <strong>Imported work missing from a student’s account?</strong> The
        student view follows the account linked to the learner record. Two
        records can share a name or email. Verify the workspace, account,
        original submission and learner ID before asking for another hand-in.
        Keep the Student role while investigating. Switching to Viewer would
        expose classmates’ work.
      </aside>

      <h2 id="change-access">Change a role or remove access</h2>
      <p>
        Find the member by email. Open their actions menu and select the desired
        role, such as <strong>Make instructor</strong>. The change takes effect
        immediately. To end access, choose <strong>Remove from tenant…</strong>{" "}
        and confirm <strong>Remove</strong>. Previous releases and overrides
        remain in the <Link href="/audit">audit log</Link>.
      </p>
      <p>
        You can grant only roles and permissions within your own authority. If
        an owner is leaving, have an owner promote a successor first. GradeLLM
        protects the last owner. Review any service keys the departing person
        used separately.
      </p>

      <h2 id="issue-key">Give a reporting job a scoped key</h2>
      <p>
        Suppose a weekly dashboard reads workspace counts from{" "}
        <code>GET /api/v1/stats/</code>. Its server needs{" "}
        <code>analytics.read</code>. It can do this job without access to
        individual grading runs.
      </p>
      <ol>
        <li>
          In <Link href="/settings/access">Access</Link>, choose{" "}
          <strong>Issue key</strong>. Name it <strong>Weekly dashboard</strong>.
          Set a future <strong>Expires</strong> date using the time zone shown.
        </li>
        <li>
          Leave <strong>Unrestricted</strong> off. Under{" "}
          <strong>Permissions</strong>, clear the preselected{" "}
          <strong>View all grading results</strong> and keep only{" "}
          <strong>View workspace analytics</strong>. Confirm one permission is
          selected, then choose <strong>Issue</strong>.
        </li>
        <li>
          Store the secret in the reporting server’s secret manager before
          closing <strong>Copy this now</strong>. This is the only time the full
          value appears. Keep it out of browser code, chat and logs.
        </li>
        <li>
          Follow the{" "}
          <Link href="/docs/api#authentication">API access check</Link> from the
          reporting server. Verify <code>active_tenant</code> and confirm{" "}
          <code>permissions</code> contains only <code>analytics.read</code>.
          Then request the stats endpoint.
        </li>
      </ol>

      <h2 id="rotate-key">Replace, rotate or revoke a key</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Situation</th>
            <th scope="col">Action</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Planned replacement</th>
            <td>
              Issue a second key with the intended permissions and expiry.
              Update the job and verify a successful request. Find the old key
              by name or prefix, choose <strong>Revoke…</strong> and confirm{" "}
              <strong>Revoke key</strong>.
            </td>
          </tr>
          <tr>
            <th scope="row">Replace the secret immediately</th>
            <td>
              On an active key, <strong>Rotate secret…</strong> immediately
              invalidates the old secret. It keeps the same permissions and
              expiry. Save the new secret, update every consumer and check the
              next request.
            </td>
          </tr>
          <tr>
            <th scope="row">Suspected exposure</th>
            <td>
              Revoke the affected key promptly. Record its name and prefix for
              investigation. Review the last-used time and audit history before
              restoring access with a fresh, scoped key.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        If a request fails, check for revoked or expired keys in Access. Compare
        the deployed key prefix and workspace slug with the intended key. For a
        permission error, check the exact{" "}
        <Link href="/docs/api#authentication">
          permissions for the operation
        </Link>
        . A prefix helps identify a key but cannot authenticate a request.
      </p>
    </>
  );
}

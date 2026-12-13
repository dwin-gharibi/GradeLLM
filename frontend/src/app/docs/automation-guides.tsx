import CodeSample from "./code-sample";
import Link from "./guide-link";

export function PipelineGuide() {
  return (
    <>
      <h2 id="design">Decide what each grader should check</h2>
      <p>
        A pipeline is a versioned rubric. Each grader answers one question and
        contributes points to the result. Graders in the same stage work
        independently. A later stage can use earlier scores when the workspace
        shares them.
      </p>
      <p>
        Try a 100-point Python exercise in a practice workspace. Ask learners to
        write <code>average(values)</code> for a list of numbers and return zero
        for an empty list. Save this example as <code>solution.py</code> in{" "}
        <Link href="/submissions">Submissions</Link>. Keep the submission ID so
        you can grade the same work twice.
      </p>
      <CodeSample label="Python">
        {
          'def average(values):\n    """Return the mean of a list of numbers, or 0 for an empty list."""\n    return sum(values) / len(values)'
        }
      </CodeSample>
      <p>
        The function returns 3 for <code>[2, 4]</code>. An empty list causes
        division by zero. The docstring promises the wrong behavior, giving you
        a second, distinct issue to check in the feedback.
      </p>
      <p>
        Open <Link href="/pipelines">Grading pipelines</Link> and select{" "}
        <strong>New pipeline</strong>. Change <strong>Pipeline name</strong> to{" "}
        <em>Python averages</em>. You need <code>rubric.read</code> to view
        pipelines and <code>rubric.write</code> to save them.
      </p>

      <h2 id="graders">Give each grader a point budget</h2>
      <p>
        Keep the two stages in the starter. Select each grader in{" "}
        <strong>Grading flow</strong> and enter the corresponding{" "}
        <strong>Grading instructions</strong> in{" "}
        <strong>Grader settings</strong>. These instructions separate a
        calculation error from an inaccurate description of the result.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Grader</th>
            <th scope="col">Points</th>
            <th scope="col">Grading instructions</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Correctness</th>
            <td>45</td>
            <td>
              Award 30 for the arithmetic mean of nonempty lists and 15 for
              returning zero on an empty list. Cite the expression or test
              result that supports each decision.
            </td>
          </tr>
          <tr>
            <th scope="row">Maintainability</th>
            <td>35</td>
            <td>
              Award 15 for descriptive names, 10 for clear control flow and 10
              for avoiding repeated calculations. Explain any deduction.
            </td>
          </tr>
          <tr>
            <th scope="row">Documentation</th>
            <td>20</td>
            <td>
              Award 10 for describing the accepted input and 10 for accurately
              describing what the implementation does with an empty list. Quote
              the relevant text.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        For each <strong>Judge</strong>, choose an available language model that
        can interpret the instructions. The starter’s <code>heuristic</code>{" "}
        measures signals in the work and can verify the workflow offline. It
        cannot apply these instructions. Check{" "}
        <Link href="/docs/judges">judge capabilities</Link> and{" "}
        <Link href="/docs/gateway">spending limits</Link> before sending work to
        a provider.
      </p>
      <p>
        Use <strong>Add grader</strong> for a separate criterion in the same
        stage, or <strong>Add stage</strong> for a later check. A pipeline can
        have up to eight stages with up to four graders each. Each grader needs
        1 to 1,000 whole points. Adding a second grader for a criterion gives
        that criterion more weight because both scores count.
      </p>
      <p>
        If a later instruction depends on earlier scores, check{" "}
        <code>judges.share_previous_scores</code> with the workspace
        administrator. Include the evidence each grader should use even when
        sharing is enabled. Add <Link href="/docs/tests">executable tests</Link>{" "}
        when you need a recorded result for a specific input.
      </p>

      <h2 id="policy">Set separate thresholds for passing and review</h2>
      <p>
        Leave <strong>Judge mode</strong> at <code>balanced</code>. Set{" "}
        <strong>Passing score</strong> to 70% and{" "}
        <strong>Review below confidence</strong> to 65%. Select{" "}
        <strong>Save pipeline</strong> to lock version 1.
      </p>
      <p>
        An instructor might give this example 30, 35 and 10 points. That totals
        75 out of 100 before any other grading adjustments. A run with that
        score and 55% confidence clears the passing threshold and still needs
        review. Check the workspace’s{" "}
        <Link href="/docs/results">release policy</Link> before using live work.
      </p>

      <h2 id="run">Run the saved version and check the evidence</h2>
      <ol>
        <li>
          In <strong>Run pipeline</strong>, select the practice{" "}
          <strong>Submission</strong>. Match the file name and the first eight
          characters of its ID. Use <strong>Next</strong> for older submissions.
        </li>
        <li>
          Select <strong>Run pipeline</strong> once. You need{" "}
          <code>submission.read</code>, <code>run.execute</code> and{" "}
          <code>run.read</code> to select work, start the run and follow it
          here.
        </li>
        <li>
          Select <strong>View run</strong>. Check the scores for all three
          graders. Does Correctness identify the zero divisor? Does
          Documentation quote the promise in the docstring? If the feedback
          cites tests, look for matching test output in the evidence.
        </li>
      </ol>
      <p>
        To automate the same run, send the saved version’s <code>id</code> as{" "}
        <code>rubric</code> and the full submission ID as{" "}
        <code>submission</code> to <code>POST /api/v1/runs/</code>. Keep{" "}
        <code>run.id</code> from the 202 response and{" "}
        <Link href="/docs/api#results">follow the run</Link>.
      </p>

      <h2 id="comparison">Compare two versions against an instructor score</h2>
      <ol>
        <li>
          Change just the Correctness instructions. Ask the grader to trace both
          sample inputs and explain what happens before assigning points. Select{" "}
          <strong>Save new version</strong> and run version 2 on the same
          submission ID.
        </li>
        <li>
          Open <strong>Compare versions</strong> on version 2. Set{" "}
          <strong>Baseline</strong> to version 1. This view uses existing runs
          and requires <code>analytics.read</code> and <code>run.read</code> in
          addition to rubric access.
        </li>
        <li>
          Expand <strong>Compare with instructor scores</strong>. Enter 75 as
          the reference percentage and set{" "}
          <strong>Tolerance (percentage points)</strong> to 5. A score of 75
          matches the reference. A score of 82 is seven points high and falls
          outside the tolerance.
        </li>
      </ol>
      <p>
        The comparison uses the latest finished run on each side for up to 100
        shared submissions. A later failed run can replace a graded result in
        this view. Inspect missing grades separately. Repeat with correct,
        partially correct and incorrect work before adopting the new version.
      </p>
      <p>
        Reference scores stay in this tab and leave recorded grades unchanged.
        Choose <strong>Save references</strong> before leaving and{" "}
        <strong>Load references</strong> to reuse them. Treat files from{" "}
        <strong>Export report</strong> as private grading records.
      </p>

      <h2 id="recovery">Resolve a blocked or incomplete run</h2>
      <ul>
        <li>
          <strong>Run pipeline is disabled.</strong> Select a submission, check
          judge availability and save the current draft. Use{" "}
          <strong>Reset draft</strong> only if you want to discard changes.
        </li>
        <li>
          <strong>Saving returns 409.</strong> Someone saved a newer version.
          Copy your edits, open the latest version in{" "}
          <strong>Saved pipelines</strong> and reapply the changes you still
          need.
        </li>
        <li>
          <strong>A grader has no verdict.</strong> Open the run and check the
          failed stage, the <Link href="/queue">queue</Link> and the{" "}
          <Link href="/docs/gateway#refusals">model call history</Link>. Resolve
          the cause before requeuing. A retry repeats all stages and can incur
          additional charges.
        </li>
      </ul>
    </>
  );
}

export function GatewayGuide() {
  return (
    <>
      <h2 id="models">Check which models can serve a request</h2>
      <p>
        Open <Link href="/settings/gateway#models">Model gateway</Link> and
        choose <strong>Models</strong>. Search by provider, group or model and
        expand a deployment group. Viewing deployments, spending and the ledger
        requires <code>analytics.read</code>. Managing service keys requires{" "}
        <code>tenant.manage</code>. Owners and admins normally have both.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Deployment status</th>
            <th scope="col">What to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Ready</th>
            <td>
              The required credential is present and the deployment is eligible
              for routing. Verify the provider accepts requests with a small
              sample before starting a batch.
            </td>
          </tr>
          <tr>
            <th scope="row">Paused</th>
            <td>
              Inspect the last error and the cooldown or quarantine details.
              Resolve the provider issue and select <strong>Refresh</strong>.
            </td>
          </tr>
          <tr>
            <th scope="row">Missing credentials</th>
            <td>
              Ask the deployment administrator to configure the named provider
              credential on the server. A GradeLLM service key authenticates
              your application to GradeLLM. Each provider uses its own
              credential.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        The groups on this screen describe routing. Service keys use a separate
        map of judges to spending groups. Check <code>model_groups</code> in{" "}
        <code>GET /api/v1/spend/model-groups/</code> before restricting a key.
        The default <code>local</code> group contains <code>heuristic</code>.
      </p>

      <h2 id="limits">Choose limits for one service</h2>
      <p>
        Suppose a course team wants to verify its feedback integration with the
        offline judge before enabling a paid model. Give this service its own
        key so you can identify its calls and revoke it independently. In{" "}
        <Link href="/settings/gateway#keys">Keys</Link>, select{" "}
        <strong>New key</strong>.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Practice setting</th>
            <th scope="col">Effect</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Name and Team</th>
            <td>COMP101 feedback, Computing</td>
            <td>Identify the service and who maintains it.</td>
          </tr>
          <tr>
            <th scope="row">Budget (USD) and Budget window</th>
            <td>5.00, Per day</td>
            <td>
              Refuse further model calls once recorded daily spending for this
              key reaches $5. The local judge incurs no provider charge.
            </td>
          </tr>
          <tr>
            <th scope="row">Requests per minute</th>
            <td>20</td>
            <td>
              Limit model calls. A single grading run may ask several judges for
              verdicts.
            </td>
          </tr>
          <tr>
            <th scope="row">Tokens per minute</th>
            <td>50000</td>
            <td>Limit the volume of model input and output across calls.</td>
          </tr>
        </tbody>
      </table>
      <p>
        Leave a limit blank to omit that limit on this key. A zero-dollar budget
        immediately blocks metered calls, including calls to the offline judge.
        Daily windows reset at midnight UTC, weekly windows on Monday and
        monthly windows on the first day of the month. A{" "}
        <strong>Lifetime</strong> budget never resets.
      </p>
      <p>
        GradeLLM checks recorded usage before each call. Calls already in
        progress can bring the final cost above the budget. Leave room for
        concurrent calls and compare key limits with the workspace’s{" "}
        <Link href="/settings/configuration?section=quotas">Daily budget</Link>.
        A larger key budget cannot raise a workspace limit.
      </p>

      <h2 id="keys">Grant only the permissions this service needs</h2>
      <ol>
        <li>
          Under <strong>API permissions</strong>, check only{" "}
          <strong>Start grading runs</strong> (<code>run.execute</code>). This
          permits the single-answer judge request and starting grading runs.
          Reading saved results separately requires <code>run.read</code>, which
          grants access to all workspace results.
        </li>
        <li>
          Under <strong>Model groups</strong>, check <code>local</code> after
          confirming the mapping. Leaving this list empty allows every group.
          Leaving API permissions empty grants no grading access.
        </li>
        <li>
          Select <strong>Create</strong>. Store the secret in your service’s
          secret manager before choosing <strong>I have copied it</strong>.
          GradeLLM displays it once. Keep it out of browser code and logs.
        </li>
      </ol>
      <p>
        You can delegate only permissions you hold. To provision the same key
        through the{" "}
        <Link href="/docs/api#authentication">authenticated API</Link>, send
        this body to <code>POST /api/v1/spend/keys/</code> instead of creating a
        second key in the console. Store the returned <code>key.id</code> for
        administration and <code>secret</code> for authentication.
      </p>
      <CodeSample label="JSON">
        {`{
  "name": "COMP101 feedback",
  "team": "Computing",
  "scopes": ["run.execute"],
  "allowed_model_groups": ["local"],
  "max_budget_usd": "5.00",
  "budget_window": "day",
  "rpm_limit": 20,
  "tpm_limit": 50000
}`}
      </CodeSample>
      <p>
        <strong>Edit limits</strong> preserves the existing permissions. To
        change them through the API, send the complete desired{" "}
        <code>scopes</code> list to{" "}
        <code>PATCH /api/v1/spend/keys/{"{id}"}/</code>. The operator must hold
        the key’s current and proposed permissions. <strong>Rotate</strong>{" "}
        invalidates the previous secret immediately. Use <strong>Revoke</strong>{" "}
        when retiring the service.
      </p>

      <h2 id="verify">Verify the key with one local request</h2>
      <ol>
        <li>
          On the service host, follow the{" "}
          <Link href="/docs/api#authentication">connection check</Link> with the
          new key. Confirm that <code>active_tenant</code> matches your
          workspace and <code>permissions</code> contains only{" "}
          <code>run.execute</code>.
        </li>
        <li>
          Run the <Link href="/docs/api#judge">single-answer example</Link> with{" "}
          <code>heuristic</code>. Look for its name in <code>verdicts</code>.
          This verifies access. Use a separate grading exercise to judge the
          quality of model feedback.
        </li>
        <li>
          Return to <strong>Keys</strong> as an administrator. Find{" "}
          <em>COMP101 feedback</em>, open its action menu and choose{" "}
          <strong>View calls</strong>. Look for a completed call with the
          expected key and judge. A zero cost is normal for this example.
        </li>
      </ol>
      <p>
        Before enabling a paid judge, confirm its group, review the{" "}
        <Link href="/docs/judges">data and media requirements</Link> and
        estimate the cost of one representative run. For example, if a run costs
        $0.04, 100 similar runs would cost about $4 before retries.
      </p>

      <h2 id="model-trial">Confirm the model that actually graded the work</h2>
      <ol>
        <li>
          Ask the operator which route the agent uses. A direct OpenRouter
          worker reads <code>OPENROUTER_API_KEY</code> from its secret store and{" "}
          <code>GRADELLM_AGENT_MODEL</code> in the form{" "}
          <code>openrouter:provider/model</code>. For a proxy, check the{" "}
          <Link href="/docs/system-design#litellm">LiteLLM model alias</Link>{" "}
          instead. Keep credentials off the browser and out of prompts.
        </li>
        <li>
          Use a synthetic answer and one explicitly assigned reviewer. Ask for a
          specific tool finding, such as the line containing a measurement.
          Select a model that supports tool calls. Confirm its availability
          before grading a full class.
        </li>
        <li>
          Open the run and compare the recorded agent tool, finding and
          criterion score. A model response alone cannot verify that a tool was
          invoked. Inspect error evidence and any turn limits. See the{" "}
          <Link href="/docs/agents#live-example">
            recorded OpenRouter exercise
          </Link>{" "}
          for a worked example.
        </li>
      </ol>
      <p>
        If a provider rejects the request, check network access from the grading
        worker, then its credential and the selected model. Test one request
        before allowing retries. Keep service keys, provider credentials and
        signed URLs out of support screenshots.
      </p>
      <h2 id="ledger">Trace spending to individual calls</h2>
      <p>
        In <Link href="/settings/gateway#overview">Overview</Link>, choose the
        period that matches your budget. Compare <strong>By key</strong>,{" "}
        <strong>By judge</strong> and <strong>By model group</strong>. These are
        different breakdowns of the same calls. Adding them together would count
        spending more than once.
      </p>
      <p>
        Use <strong>View calls</strong> to inspect the matching records in the{" "}
        <Link href="/settings/gateway#ledger">Ledger</Link>. Check the
        timestamp, model, tokens, cost and outcome. A key marked{" "}
        <strong>Unassigned</strong> means the call has no service key
        attribution. Refusals appear in history even though they do not add to
        spending.
      </p>

      <h2 id="refusals">Find the reason a call stopped</h2>
      <p>
        Filter the ledger by <strong>Refused</strong>. Check the refusal code
        before changing a budget. If the API rejected the request before it
        reached the gateway, verify authentication and permissions first.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Refusal code</th>
            <th scope="col">Next action</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>model_not_allowed</code>
            </th>
            <td>
              Choose a judge in an approved group or ask the key owner to
              approve the specific group.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>key_budget_exhausted</code>
            </th>
            <td>
              Check the key’s current window. Wait for the reset or request an
              approved increase. A lifetime limit requires an explicit change.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>tenant_budget_exhausted</code>
            </th>
            <td>
              Review spending across the workspace with an administrator before
              resuming the batch.
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>key_rpm_exceeded</code>
            </th>
            <td>Space out calls and reduce concurrent grading jobs.</td>
          </tr>
          <tr>
            <th scope="row">
              <code>key_tpm_exceeded</code>
            </th>
            <td>
              Wait for the rate window to clear and check the size of the
              submitted files and requested responses.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        For <strong>Unavailable</strong> or <strong>Error</strong>, return to
        Models and inspect the provider status. Check the run’s existing
        verdicts and costs before retrying a multi-grader job.
      </p>
    </>
  );
}

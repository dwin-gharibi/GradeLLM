import CodeSample from "./code-sample";
import Link from "./guide-link";

const recordedGrades = [
  {
    answer: "The distance was 42 metres.",
    reviewer: "Measurement units",
    tool: "Units",
    findings: "Line 1 · metres · 1 found\nMissing · seconds",
    calls: 1,
    score: 12.5,
    verdict:
      "The answer.txt contains 'metres' once on line 1, satisfying the presence of one unit. 'seconds' is explicitly missing. According to the criterion, half the available credit (25.0) is awarded for each unit present. Since only one unit (metres) is present, the score is 12.5. The absence of seconds means no credit for that unit.",
    limit: false,
  },
  {
    answer: "The experiment took 15 seconds to travel 30 metres.",
    reviewer: "Measurement units",
    tool: "Units",
    findings: "Line 1 · metres · 1 found\nLine 1 · seconds · 1 found",
    calls: 2,
    score: 25,
    verdict:
      "The submission's answer.txt contains both 'metres' and 'seconds' on Line 1 (found via tool calls [0] and [1]). The criterion awards half the available credit (12.5) for each unit present. Since both units are present, the full 25.0 is earned.",
    limit: true,
  },
  {
    answer: "The elapsed time was 8 seconds.",
    reviewer: "Lab report",
    tool: "Report inspector",
    findings:
      "Units · Missing · metres\nUnits · Line 1 · seconds · 1 found\nMarkdown outline · 0 ATX headings",
    calls: 1,
    score: 12.5,
    verdict:
      "The answer.txt file contains 'seconds' on line 1 but is missing 'metres'. According to the criterion, half the available credit (25.0) is awarded for each unit present. Since only one unit ('seconds') is present, the appropriate score is 25.0 * 0.5 = 12.5. The investigation confirmed the presence of seconds and absence of metres, so half credit is justified.",
    limit: false,
  },
  {
    answer: "My measurements were 8 and 30.",
    reviewer: "Lab report",
    tool: "Report inspector",
    findings:
      "Units · Missing · metres\nUnits · Missing · seconds\nMarkdown outline · 0 ATX headings",
    calls: 2,
    score: 0,
    verdict:
      "The assignment brief specifies checking answer.txt for the units 'metres' and 'seconds', awarding half the available credit (12.5 each) for each unit present. The actual answer.txt content is My measurements were 8 and 30., which contains neither 'metres' nor 'seconds'. Both required units are absent, so zero credit is earned for this criterion. The investigation confirms the absence of both units with no contradiction.",
    limit: true,
  },
];

export default function AgentGuide() {
  return (
    <>
      <h2 id="reviewer">Define a reviewer for one question</h2>
      <p>
        Suppose a rubric asks learners to document the input their program
        accepts. A reviewer can locate the README and quote the relevant passage
        without running the submission. Start with this narrow task and check
        the tools the reviewer can actually use before assigning it.
      </p>
      <p>
        Open <Link href="/settings/graders">Grader agents</Link> in Settings and
        select <strong>Define a reviewer</strong>. Viewing and previewing
        profiles requires <code>rubric.read</code>. Creating or editing them
        requires <code>rubric.write</code>. An administrator with{" "}
        <code>tenant.manage</code> can configure the team and connect remote
        tools.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Example</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Name</th>
            <td>Input documentation</td>
          </tr>
          <tr>
            <th scope="row">Identifier</th>
            <td>
              <code>input-documentation</code>
            </td>
          </tr>
          <tr>
            <th scope="row">What it is for</th>
            <td>
              Check whether the README describes the required input format.
            </td>
          </tr>
          <tr>
            <th scope="row">Brief</th>
            <td>
              Locate the README. Quote the lines that specify input fields,
              their order and a sample value. Name any missing details. If you
              cannot read the file, explain why and leave the check unresolved.
            </td>
          </tr>
          <tr>
            <th scope="row">Runs on</th>
            <td>readme, input format, documentation</td>
          </tr>
        </tbody>
      </table>
      <p>
        Choose a unique identifier. An active custom reviewer named{" "}
        <code>correctness</code>, <code>security</code> or{" "}
        <code>documentation</code> replaces that built-in specialist. Keywords
        help the planner choose a specialist. They do not guarantee a call.
      </p>

      <h2 id="tools">Limit the reviewer to the tools it needs</h2>
      <ol>
        <li>
          Keep <strong>Read the submission</strong> selected. A skill groups
          related tools. Selecting a skill also selects its prerequisites.
          Removing a prerequisite removes dependent skills.
        </li>
        <li>
          Under <strong>Tool access</strong>, choose{" "}
          <strong>Selected tools only</strong>. Keep only <code>ls</code> and{" "}
          <code>read_file</code>. Use <strong>Find a tool</strong> to locate a
          specific grant.
        </li>
        <li>
          Check <strong>Effective tools</strong>. This reviewer should have
          exactly two tools. It can find and read files. It cannot execute the
          examples it reads.
        </li>
      </ol>
      <p>
        <strong>All tools from selected skills</strong> includes future tools
        added to those skills. An explicit selection limits access to the named
        tools. <strong>No tools</strong> removes direct tool access while
        preserving the chosen skills. Check the effective list again after
        changing a skill, extension or sandbox mode.
      </p>
      <p>
        For a format-specific check, try <Link href="/skills">Skill Lab</Link>.
        Choose an inspection, use synthetic text and select{" "}
        <strong>Run inspection</strong>. Once the findings look useful,{" "}
        <strong>Create reviewer</strong> opens a draft with that inspection.
        Review its brief and narrow the grants before saving.
      </p>

      <h2 id="sandbox">Choose how the reviewer handles files</h2>
      <p>
        Set <strong>Sandbox mode</strong> to <strong>Read-only</strong> for the
        README exercise. The mode controls this reviewer’s access. Other
        reviewers and separate test workers have their own permissions.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Mode</th>
            <th scope="col">When to use it</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Shared</th>
            <td>
              The default uses the investigation’s workspace. Reviewers can
              inspect files created by earlier steps in that workspace.
            </td>
          </tr>
          <tr>
            <th scope="row">Isolated copy</th>
            <td>
              Give this reviewer a fresh disposable copy when another reviewer’s
              test files could change the outcome. By default it uses the
              worker’s provider. Select a{" "}
              <Link href="/docs/sandboxes">named sandbox</Link> to apply a
              specific target and limits.
            </td>
          </tr>
          <tr>
            <th scope="row">Read-only</th>
            <td>
              Allow granted inspection tools and explicitly assigned MCP
              references. Block commands, test execution, probe files, edits,
              browser tests and desktop interactions.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        A mode can suppress a selected tool without removing the saved grant.
        Remove unwanted grants before switching back to a less restrictive mode.
        For graphical work, <strong>New browser reviewer</strong> and{" "}
        <strong>New desktop reviewer</strong> provide starting profiles. Their
        tools also need a worker with visual sandbox support.
      </p>

      <h2 id="harness">Control delegation and investigation length</h2>
      <p>
        The <strong>Harness</strong> controls how the reviewer investigates.
        Choose <strong>Focused</strong> for the README reviewer. It can make up
        to three model calls per investigation and cannot delegate to
        specialists when it leads. This limit applies to the reviewer’s
        investigation. Planning, other criteria and the final grading decision
        can add model calls to the run.
      </p>
      <p>
        Choose <strong>Standard</strong>, the default, for a lead that should
        consult specialists. Check each specialist’s own grants. A lead with
        read-only access could delegate to a specialist with execution access.
        The <strong>Step budget</strong> accepts 3 to 80 steps. Team and
        deployment limits can lower the effective ceiling.
      </p>
      <p>
        Select <strong>Define</strong>. In the saved reviewer’s actions menu,
        choose <strong>Preview its prompt</strong>. Confirm the two tool names
        and read the system prompt, including GradeLLM’s evidence instructions.
        This preview does not start a grading run or call the tools. Use{" "}
        <strong>Edit…</strong> and <strong>Save changes</strong> to revise it.
      </p>

      <h2 id="mcp">Give a reviewer access to a fixed course reference</h2>
      <p>
        If the input specification lives on an approved Model Context Protocol
        (MCP) server, an administrator can expose a single reference lookup.
        Skip this step when the assignment already contains the reference.
      </p>
      <ol>
        <li>
          In <Link href="/extensions">Custom extensions</Link>, select{" "}
          <strong>Connect MCP</strong>. Give the lookup a descriptive title,
          such as <em>Course input specification</em>, and explain what it
          returns.
        </li>
        <li>
          Enter the approved HTTPS <strong>MCP endpoint</strong> for Streamable
          HTTP. Use the separate <strong>Bearer token</strong> field if
          required. Keep credentials out of the URL, instructions and arguments.
        </li>
        <li>
          Choose <strong>Discover read-only tools</strong> and select the{" "}
          <strong>Remote tool</strong>. Discovery contacts the server. The
          server declares which tools are read only. Confirm its behavior before
          trusting the declaration.
        </li>
        <li>
          Enter <strong>Fixed JSON arguments</strong> matching the tool’s
          schema. For a lookup that accepts a document identifier, you could use{" "}
          <code>{'{"document":"input-spec-v2"}'}</code>. Keep learner data out
          of the arguments.
        </li>
        <li>
          Select <strong>Create extension</strong>. <strong>Test tool</strong>{" "}
          makes a real remote call. Check that the returned text identifies the
          intended course and version.
        </li>
        <li>
          Edit the reviewer. Use <strong>Find an MCP server</strong> to locate
          the extension and grant it. If you selected individual tools, include
          its <code>mcp_</code> tool in that selection. Check{" "}
          <strong>Effective tools</strong> and update the brief to ask for a
          comparison with the reference.
        </li>
      </ol>
      <p>
        GradeLLM checks the server’s <code>readOnlyHint</code> before each call,
        sends the configured arguments and returns up to 4,096 characters of
        text. The reviewer cannot add arguments or attach submission files to
        this lookup. A read-only sandbox still permits the granted remote call.
        To keep the reviewer offline from MCP, omit the remote grant.
      </p>

      <h2 id="team">Assign the reviewer to a practice assignment</h2>
      <ol>
        <li>
          From Grader agents, choose{" "}
          <Link href="/settings/configuration?section=agents">
            Configure team
          </Link>
          . Under <strong>Apply settings to</strong>, select a practice
          assignment. Choose <strong>Workspace defaults</strong> for a wider
          rollout.
        </li>
        <li>
          Enable <strong>Use grader agents</strong>. Choose{" "}
          <code>input-documentation</code> as the lead profile. A custom lead
          must be active. The focused lead will handle this exercise itself.
        </li>
        <li>
          For a standard lead, choose up to 12 other active{" "}
          <strong>Specialists</strong>. An empty list permits all other active
          specialists. Choose specific names when you need a restricted team.
        </li>
        <li>
          Set <strong>Maximum steps</strong> and{" "}
          <strong>Maximum self-reviews</strong>. For a short first exercise, try
          12 steps and zero self-reviews. Select <strong>Check</strong>, enter a{" "}
          <strong>Reason for change</strong> and select <strong>Save</strong>.
        </li>
      </ol>
      <p>
        Start a new standard rubric run on a synthetic submission with a README.
        The run needs the <code>agent.langgraph</code> worker and an available
        agent model. The profile’s <strong>Model</strong> field is
        informational. The worker supplies the actual model. Check{" "}
        <Link href="/docs/gateway">model costs and limits</Link> first.{" "}
        <Link href="/docs/pipelines">Pipeline</Link> graders use the judges
        assigned to their branches.
      </p>

      <h2 id="voice-and-images">Grade a diagram and a spoken explanation</h2>
      <p>
        A learner submits a circuit diagram and a one-minute explanation. Ask
        the reviewer to identify the component the learner describes at 00:20,
        check the connection against the drawing and cite both the timestamp and
        the location. Try a second recording that contradicts the drawing.
        Review the citations yourself before releasing a grade.
      </p>
      <ol>
        <li>
          In <Link href="/judge">Judge anything</Link>, attach a PNG, JPEG, GIF
          or WebP image. Choose <strong>Image pixels</strong> to evaluate the
          drawing. Text-only OCR is useful for printed labels and misses visual
          relationships.
        </li>
        <li>
          Choose <strong>Record voice</strong>, allow the microphone and select{" "}
          <strong>Stop and attach</strong>. Play back the WAV before sending it.
          Recording needs HTTPS or localhost and lasts up to two minutes. You
          can also attach a WAV or MP3 and choose{" "}
          <strong>Full recording</strong>. The file stays in your browser until
          you inspect it or request a grade.
        </li>
        <li>
          Select <code>langgraph-agentic</code> with both audio and image
          support. Quick judgments use the final grader without a sandbox. For a
          recorded run with tools, open{" "}
          <Link href="/settings/configuration?section=agents">
            Configuration
          </Link>
          , select the assignment, enable <strong>Use grader agents</strong> and{" "}
          <strong>Send images and voice to the agent</strong>, then validate and
          save. Run a standard rubric with an approved sandbox.
        </li>
      </ol>
      <p>
        The assignment option sends original images and audio matching each
        criterion to the lead and the final grader. It is independent of panel
        sampling. Limit the inputs to eight files and 8 MiB combined. Each tool
        turn or retry can incur another media charge. Use only recordings
        approved for the provider. GradeLLM uses in-memory checkpoints for this
        path. Original submissions, feedback and cited excerpts still follow
        your retention policy.
      </p>
      <h3>Configure a compatible model</h3>
      <p>
        On the API and grading workers, set <code>GRADELLM_AGENT_MODEL</code> to{" "}
        <code>openrouter:vendor/model</code> or <code>litellm:route</code> with
        your actual model ID and provider credentials. Declare supported inputs
        with <code>GRADELLM_AGENT_MEDIA_KINDS=image,audio</code> or just one of
        those values. With the Compose LiteLLM overlay, use{" "}
        <code>GRADELLM_LITELLM_AGENT_MODEL</code> and{" "}
        <code>GRADELLM_LITELLM_AGENT_MEDIA_KINDS</code> instead. Recreate those
        services. Check support for tools and both input types on the same
        route. The catalogue shows your declaration. Only a trial with both
        files verifies it.
      </p>
      <p>
        An <code>agent.media_unavailable</code> event means the worker could not
        deliver the requested inputs. Check the file formats, sizes, worker
        configuration and original uploads. Hold the grade for review even if a
        different judge provided a score.
      </p>
      <h2 id="research">Check a claim against public references</h2>
      <p>
        For a question about a public standard, grant search or fetch for one{" "}
        <Link href="/docs/sandboxes#research">approved provider</Link>. Ask the
        reviewer to quote the submitted claim, cite the public source and mark
        anything it could not verify. Keep the search phrase independent of the
        learner and their work.
      </p>
      <p>
        In the run’s Agents tab, match the cited URLs to the sources the tools
        actually returned. Check failed calls before treating a missing citation
        as a missing fact. Print the investigation report for review. Read the
        report before sharing it because a reviewer may quote a submission.
      </p>
      <h2 id="evidence">Verify what the reviewer actually did</h2>
      <p>
        Open the result in <Link href="/runs">Runs</Link> and select{" "}
        <strong>Agents</strong> with <code>run.read</code> access. Expand the
        recorded calls and compare the quoted lines with the submitted README. A
        second sample with the README omitted should produce a clear account of
        the missing evidence. Check the recorded findings before{" "}
        <Link href="/docs/results">releasing the grade</Link>.
      </p>
      <ul>
        <li>
          <strong>No activity.</strong> Check the assignment scope, team
          settings and worker selection. Search{" "}
          <Link href="/evidence">Evidence</Link> for{" "}
          <code>agent.unavailable</code> or <code>agent.refused</code>.
        </li>
        <li>
          <strong>No execution.</strong> Check for <code>agent.no_sandbox</code>
          . An explicitly configured team stops if its sandbox is unavailable. A
          standalone judge can still assess supplied text. A reading alone
          cannot confirm runtime behavior.
        </li>
        <li>
          <strong>Missing tool.</strong> Verify its skill, the individual
          selection, sandbox mode and extension status. Pausing an extension
          removes its tool from effective grants while preserving the saved
          selection.
        </li>
      </ul>

      <h2 id="live-example">How two reviewers scored four answers</h2>
      <p>
        On December 12, 2026, we graded four practice answers through OpenRouter
        with <code>nvidia/nemotron-3.5-lightning:free</code>. Each answer went
        to one focused reviewer. The criterion awarded 12.5 points for
        mentioning
        <em> metres</em> and 12.5 for <em>seconds</em>. The other criteria in
        the test rubric are excluded from these scores.
      </p>
      <p>
        Measurement units ran a custom skill. Lab report ran a plugin that
        combined that skill with a Markdown outline check. Each reviewer could
        inspect <code>answer.txt</code> using only its assigned tool. Expand an
        answer to compare the recorded tool output with the verdict.
      </p>
      {recordedGrades.map((item) => (
        <details key={item.answer}>
          <summary>
            <strong>{item.score} / 25</strong>
            {" · "}
            {item.answer}
          </summary>
          <p>
            {item.reviewer} · {item.tool} · {item.calls}{" "}
            {item.calls === 1 ? "call" : "calls"}
          </p>
          <pre>{item.findings}</pre>
          <p>{item.verdict}</p>
          {item.limit && (
            <p>
              <strong>Review the evidence.</strong> The reviewer reached its
              ten-turn limit before writing a summary. The judge scored the
              available findings.
            </p>
          )}
        </details>
      ))}
      <p>
        All four criterion scores matched the rule. Three full submissions still
        went to human review. These records come from a separate test
        environment. Opening them makes no model calls. To run an online review,
        check your{" "}
        <Link href="/docs/deployment#docker">provider credentials</Link> and the
        reviewer’s model.
      </p>
      <h2 id="api">Reproduce the profile through the API</h2>
      <p>
        Use an{" "}
        <Link href="/docs/api#authentication">authenticated request</Link> to{" "}
        <code>POST /api/v1/graders/</code> if you skipped the console example.
        This creates a real reviewer in the selected workspace. Use a new
        identifier if the sample already exists.
      </p>
      <CodeSample label="JSON">
        {`{
  "slug": "input-documentation",
  "title": "Input documentation",
  "description": "Check the README for the required input format.",
  "brief": "Locate the README and quote the lines describing input fields, order and a sample value. State which details are missing.",
  "triggers": ["readme", "input format", "documentation"],
  "skills": ["read"],
  "tool_allowlist": ["ls", "read_file"],
  "sandbox_mode": "read_only",
  "harness": "focused",
  "max_steps": 12
}`}
      </CodeSample>
      <p>
        Use the returned <code>id</code> with{" "}
        <code>GET /api/v1/graders/{"{id}"}/preview/</code>. Verify{" "}
        <code>tools</code> contains only <code>ls</code> and{" "}
        <code>read_file</code> and <code>model_call_limit</code> is 3. For{" "}
        <code>PATCH /api/v1/graders/{"{id}"}/</code>, send compatible skills and
        grants together. <code>tool_allowlist</code> accepts <code>null</code>{" "}
        for all skill-derived tools or <code>[]</code> for none.
      </p>
      <p>
        For an existing MCP extension, look up its <code>remote_</code> skill
        and corresponding <code>mcp_</code> tool in{" "}
        <code>GET /api/v1/skills/</code>. Add the skill alongside{" "}
        <code>read</code> and include its tool in any explicit allowlist. Always
        check the resulting preview before assigning the profile.
      </p>
    </>
  );
}

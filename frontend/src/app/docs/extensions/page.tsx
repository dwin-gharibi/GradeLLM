import CodeSample from "../code-sample";
import Link from "../guide-link";
import { GuidePage, guideMetadata } from "../guide-page";

export const metadata = guideMetadata("extensions");

const draft = `# Methodology
We timed five runs of the same program.
# Results
The median was 24 ms.
TODO explain limitations.`;

export default function Page() {
  return (
    <GuidePage slug="extensions">
      <h2 id="choose">Decide what the reviewer needs to find</h2>
      <p>
        A lab report should explain the method and acknowledge a limitation. A
        learner might use both words in a sentence promising to finish the
        report later. Build a check that leads the reviewer to the relevant
        lines, then use the rubric to decide whether those lines earn credit.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Question</th>
            <th scope="col">Where to start</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Which headings appear in the report?</th>
            <td>
              Try Markdown outline in <Link href="/skills">Skill Lab</Link>.
            </td>
          </tr>
          <tr>
            <th scope="row">
              Does the text mention limitations or contain TODO?
            </th>
            <td>Create a skill with required terms and terms to avoid.</td>
          </tr>
          <tr>
            <th scope="row">Can the reviewer check both in one call?</th>
            <td>Combine the outline and the skill in an inspection plugin.</td>
          </tr>
        </tbody>
      </table>
      <p>
        Previewing a saved inspection requires <code>rubric.read</code>. A
        workspace owner or administrator with <code>tenant.manage</code> can
        manage extensions. Editing a reviewer requires <code>rubric.write</code>
        . Use synthetic text because anyone with access to the lab can read
        saved samples.
      </p>

      <h2 id="skill">Build a report checklist</h2>
      <ol>
        <li>
          In <Link href="/extensions">Custom extensions</Link>, select{" "}
          <strong>New skill</strong>. Use <strong>Report sections</strong> as
          the title. In <strong>Description</strong>, enter “Locate the method,
          limitations and unfinished passages in a lab report.”
        </li>
        <li>
          Enter <code>Method</code> and <code>Limitations</code> on separate
          lines under <strong>Required terms</strong>. Enter <code>TODO</code>{" "}
          under <strong>Terms to avoid</strong>. Keep both matching options off.
        </li>
        <li>
          Paste this draft into <strong>Sample text</strong> and select{" "}
          <strong>Run sample</strong>. The API checks the draft without saving
          the skill, asking a model or creating a grade.
        </li>
      </ol>
      <CodeSample label="Markdown · Draft report">{draft}</CodeSample>

      <h2 id="matching">Test where a match can mislead you</h2>
      <p>
        Change one setting at a time and run the sample again. For each matching
        term, the result gives the first line and the number of occurrences.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Settings</th>
            <th scope="col">Method</th>
            <th scope="col">Limitations</th>
            <th scope="col">TODO</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Both off</th>
            <td>Line 1</td>
            <td>Line 5</td>
            <td>Avoid, line 5</td>
          </tr>
          <tr>
            <th scope="row">Whole words only</th>
            <td>Missing</td>
            <td>Line 5</td>
            <td>Avoid, line 5</td>
          </tr>
          <tr>
            <th scope="row">Whole words only and Case sensitive</th>
            <td>Missing</td>
            <td>Missing</td>
            <td>Avoid, line 5</td>
          </tr>
        </tbody>
      </table>
      <p>
        The default search finds <code>Method</code> inside{" "}
        <code>Methodology</code>. Whole-word matching excludes it. Case
        sensitivity also excludes lowercase <code>limitations</code>. For a
        course that accepts either capitalization, keep{" "}
        <strong>Whole words only</strong> on, turn{" "}
        <strong>Case sensitive</strong> off and select{" "}
        <strong>Create extension</strong>.
      </p>
      <aside>
        <strong>Choose terms the assignment actually requires.</strong> If
        “Methodology” is an acceptable heading, a missing “Method” deserves a
        closer look. Each required term is checked separately. Adding both
        spellings would ask for both. You can enter up to 20 distinct literal
        terms across the lists, each up to 96 characters.
      </aside>

      <h2 id="plugin">Combine the checklist with a Markdown outline</h2>
      <ol>
        <li>
          Select <strong>New plugin</strong>. Name it{" "}
          <strong>Lab report review</strong> and describe it as “Compare report
          headings with the text in each section.”
        </li>
        <li>
          Select <strong>Markdown outline</strong> and{" "}
          <strong>Report sections</strong>. Use the up and down controls to put
          the outline first. Paste the same draft into{" "}
          <strong>Sample text</strong>.
        </li>
        <li>
          Add the following <strong>Reviewer instructions</strong>. Select{" "}
          <strong>Run sample</strong>. Expect two Markdown headings, a missing
          Method, and two findings on line 5. The preview checks the file. A
          reviewer uses the instructions during grading.
        </li>
      </ol>
      <CodeSample label="Reviewer instructions">{`Inspect report.md. Quote the line that describes the method.
Find a limitation and explain how it could affect the result.
A heading or a promise to add a section is insufficient evidence.
If a section uses another name, read it before reporting it missing.`}</CodeSample>
      <p>
        Select <strong>Create extension</strong>. Each plugin can run one to
        four distinct checks on a single file. Choose installed inspections and
        active skills from this workspace. Plugins cannot contain another
        plugin, a command or an <Link href="/docs/agents#mcp">MCP tool</Link>.
      </p>

      <h2 id="verify">Check a second report before assigning the plugin</h2>
      <p>
        Select <strong>Try in Skill Lab</strong> on the plugin. Replace the{" "}
        <strong>Inspection input</strong> with the revision below and select{" "}
        <strong>Run inspection</strong>.
      </p>
      <CodeSample label="Markdown · Revised report">{`# Method
We timed five runs of the same program.
# Results
The median was 24 ms.
# Limitations
All runs used a warm cache, which may understate the first load time.`}</CodeSample>
      <p>
        Expect three headings, Method on line 1, Limitations on line 5 and{" "}
        <strong>Absent as requested</strong> for TODO. Line 6 gives a reason to
        award credit for the limitation. Remove that line and repeat the
        inspection. The headings and term matches still pass. A reviewer should
        now flag the empty section.
      </p>

      <h2 id="assign">Give one practice reviewer the combined tool</h2>
      <ol>
        <li>
          In <Link href="/settings/graders">Grader agents</Link>, choose{" "}
          <strong>Define a reviewer</strong>. Name it{" "}
          <strong>Lab reviewer</strong> with the identifier{" "}
          <code>lab-report-review</code>. Under <strong>What it is for</strong>,
          enter “Assess the method and limitations of a lab report.” For the{" "}
          <strong>Brief</strong>, use “Run Lab report review on report.md. Quote
          the method and explain how each stated limitation could affect the
          measurements.”
        </li>
        <li>
          Select <strong>Read the submission</strong> and{" "}
          <strong>Lab report review</strong>. The plugin grants one combined
          tool. Grant the skill separately only if the reviewer needs to run it
          independently. Under <strong>Effective tools</strong>, confirm the
          inspection is available alongside the file readers.
        </li>
        <li>
          Choose <strong>Read-only</strong> and a <strong>Focused</strong>{" "}
          harness. Select <strong>Define</strong>. In the reviewer’s actions,
          choose <strong>Preview its prompt</strong>. Verify the tool and
          instructions.
        </li>
        <li>
          In{" "}
          <Link href="/settings/configuration?section=agents">
            Configure team
          </Link>
          , choose a practice assignment under{" "}
          <strong>Apply settings to</strong>. Enable{" "}
          <strong>Use grader agents</strong>, select{" "}
          <code>lab-report-review</code> as the lead, check the{" "}
          <Link href="/docs/agents#team">team limits</Link> and save the change.
        </li>
        <li>
          With a configured agent model and sandbox, grade each sample as{" "}
          <code>report.md</code>. Open <strong>Agents</strong> on the run in{" "}
          <Link href="/runs">Runs</Link>. Find the actual inspection call, then
          compare its findings with the cited lines and the verdict.
        </li>
      </ol>
      <p>
        A grant lets a reviewer call a tool. If the trace shows no call, check
        the active lead, selected tools and extension status. See the{" "}
        <Link href="/docs/agents#live-example">recorded example</Link> for a
        skill and plugin used in grading. For a check that must run on each
        submission, use an <Link href="/docs/tests">instructor test</Link>.
      </p>

      <h2 id="retire">Change or retire a shared check</h2>
      <p>
        Editing a skill changes the rules used by plugins that reference it. Use{" "}
        <strong>Duplicate</strong> to trial new requirements separately. Use{" "}
        <strong>Hide</strong> in the <Link href="/plugins">Plugin Library</Link>{" "}
        to change only your view.
      </p>
      <ol>
        <li>
          To stop just the combined check, pause the plugin. To stop the shared
          rule everywhere, choose <strong>Pause</strong> on the skill. Review
          the affected plugins before confirming{" "}
          <strong>Pause skill and plugins</strong>.
        </li>
        <li>
          To restore service, resume the skill first. Check each dependent
          plugin and resume it individually. Repeat both sample inspections.
        </li>
        <li>
          For permanent removal, detach the extension from all reviewer
          profiles. Remove the skill from every plugin, including paused ones.
          Delete an unused plugin first if the skill is its only check. Then
          delete the skill.
        </li>
      </ol>
    </GuidePage>
  );
}
